#!/usr/bin/env python3
"""Figures for the Mon 2026-09-21 meeting: eight slides -- TWO TECHNICAL NOVELTIES and the model that ties them to every published
rule (user 09-20: "a technical novelty, not something we measured"; "let's focus on novelty 1 and 2"; RL is off the table; the
professors' token-size condition is not a novelty after LMCache / MTDS / py-kvcache -- it lives INSIDE novelty 1, made adaptive),
and the answers to the professors' three points of 09-14.

    fig_0921.py [meeting_dir]  -> <meeting_dir>/svg/*.svg          (default: slides/09212026)

What they said on 09-14 (docs/meetings/meeting_2026-09-14_feedback.md) and where each answer is:
  1. "there is already a paper on this" (FairCache, TPDS 2026)      -> slide 2: a different decision at a different layer
  2. "decide by token size" (LMCache sec 8.7's own sentence)          -> slide 3: tokens cancel; run here it never fires;
                                                                        shipped by LMCache as a setting, calibrated by
                                                                        py-kvcache (the 09-20 sweep), fitted by T104
  3. "give us a methodology proposal from the literature"            -> slide 5 (the ladder) + docs/proposal/
  the board (photo slides/09142026/S__20324355.jpg): "Modeling: is there any formal model? Assumptions. Trade-offs.",
     vLLM's scheduler in four letters (B, L, S, G), "which part of prompt becomes a prefix?", "where is the directory?
     checking time"                                                  -> slide 4 (the model) + the proposal's sec 3
  and what is new since Monday: slide 6 (T102, one configuration for both models), slide 7 (T96, Qwen beyond the page
  cache); slide 8 is what the next step needs.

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
MODEL = "results/notes/system_model_parameters_2026-09-20.md"

SLIDES = {1: ("01_what_you_asked", "your points"), 2: ("02_two_novelties", "point 3: the proposal"),
          3: ("03_the_model", "the board: the model"), 4: ("04_novelty1_adaptive_token_threshold", "novelty 1 · your point 2"),
          5: ("05_novelty2_gated_admission", "novelty 2"), 6: ("06_faircache_vs_ours", "point 1"),
          7: ("07_qwen_beyond_page_cache", "evidence: the second model"), 8: ("08_what_the_next_step_needs", "the ask")}

# printed string -> (the exact substring that must be in the source, source file, locator)
FACTS = {
    "0 of 575": ("declined 0 of 575", Q, "tasks[T82].result"), "+11 ± 103": ("+11 +/- 103", Q, "tasks[T82].result"),
    "84%": ("declined 84%", Q, "tasks[T82].result"), "+54 ± 30": ("+54 +/- 30", Q, "tasks[T82].result"),
    "+3,373 ± 105": ("+3,373 +/- 105", Q, "tasks[T76].result"), "−2,859": ("-2,859", Q, "tasks[T76].result"),
    "+20 ± 63": ("+20 +/- 63", Q, "tasks[T76].result"), "2,232 → 621 GB": ("2,232 -> 621 GB", Q, "tasks[T76].result"),
    "−23 ± 13": ("-23 +/- 13", Q, "tasks[T53].result"), "+1,033 ± 36": ("+1,033 +/- 36", Q, "tasks[T53].result"),
    "−2,388 ± 60": ("-2,388 +/- 60", Q, "tasks[T53].result"),
    "+925 ± 56": ("+925 +/- 56", Q, "tasks[T58].result"),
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
    # the system model's parameter values, each with where it was read (the note)
    "B = 4": ("`--max-num-seqs 4`", MODEL, "text"), "6,770": ("**6,770** tokens on average", MODEL, "text"),
    "2,048": ("**2,048** tokens per step", MODEL, "text"), "65,536": ("**65,536 tokens** of GPU KV cache", MODEL, "text"),
    "5.6 µs": ("| 13 | 5.6 µs |", MODEL, "text"), "13.6 µs": ("| 32 | 13.6 µs |", MODEL, "text"), "77 ms": ("256 × 300 µs = 77 ms", MODEL, "text"),
    # the rule as an adaptive token threshold: a worked example from the formula (the note says so), not a measurement
    "2,700": ("**2,662 tokens** (about 2,700)", MODEL, "text"), "8,000": ("**7,985 tokens** (about 8,000)", MODEL, "text"),
    # T102 (gated admission, both models), banked 09-20
    "+14 ± 11": ("tQ +14 +/- 11", Q, "tasks[T102].result"), "0 of 627 lost": ("627 priced hits, 0 lost", Q, "tasks[T102].result"),
    "11,882": ("all 11,882 offers stored", Q, "tasks[T102].result"), "+680 ± 50": ("tL +680 +/- 50", Q, "tasks[T102].result"),
    "2,677 GB": ("device wrote 2,677 GB", Q, "tasks[T102].result"), "183 of 183": ("declined 183 of 183", Q, "tasks[T102].result"),
    "1 of 255": ("rank 0 lost 1 of 255", Q, "tasks[T102].result"), "882 and 847": ("882 and 847 MB/s against 873", Q, "tasks[T102].result"),
    "4,653": ("4,653 MB/s at 14:29:45", MODEL, "text"), "882 MB/s": ("882 (14:33:45)", MODEL, "text"),
    # T107 (the Llama pair again, one latch per engine), banked 09-20
    "+368 ± 18": ("tL +368 +/- 18", Q, "tasks[T107].result"), "2,105 GB": ("device wrote 2,105 GB", Q, "tasks[T107].result"),
    "201 MB/s": ("measured 201 MB/s", Q, "tasks[T107].result"), "215 of 216": ("declined 215 of 216", Q, "tasks[T107].result"),
    "15,617 of 24,949": ("15,617 of 24,949 offers stored", Q, "tasks[T107].result"), "4,680 of 16,588": ("4,680 of 16,588", Q, "tasks[T107].result"),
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
          "Three points from the 09-14 meeting and the board. Each answer is checked against a paper's own text or a run that is already banked.")
    rows = [
        ("1", "“There is already a paper on this.”",
         "FairCache (IEEE TPDS 2026), read in full. It decides WHICH TENANT's request runs next and WHICH BLOCK is evicted, for "
         "fairness. On a cache hit it always loads. Ours decides, for one hit, LOAD IT OR RECOMPUTE IT. A different decision, at a "
         "different layer of the same stack, and the two compose.", PURPLE, "slide 6"),
        ("2", "“The novelty could be a fetch-or-recompute condition on token size.”",
         f"That condition exists already: LMCache ships it as a setting ({fact('min_retrieve_tokens')}, off by default), MTDS (2026) implements "
         "it, and py-kvcache (Sep 2026) calibrates it per drive. At our prompt lengths the token count nearly cancels, so it acts as a "
         f"constant: run inside LMCache it declined {fact('0 of 575')} hits. Novelty 1 is your condition made ADAPTIVE: the threshold is computed per hit.",
         IO_C, "slide 4"),
        ("3", "“Give us a methodology proposal, your thinking from the literature.”",
         "Written (docs/proposal/), as TWO TECHNICAL NOVELTIES and the model that ties them to every published rule; for each, what is new "
         "against the closest work, what is already shown and what remains to prove. New since Monday: a prior-art sweep that found the closest "
         "work, and three runs on the two rules and the second model.", OURS_C, "slides 2, 4, 5"),
        ("4", "On the board: “Is there any formal model? Assumptions? Trade-offs?”",
         "Now §3 of the proposal, in the board's own letters (B, L, S, G): a cache hit is a reduction of L, the rule is a proposition over that "
         "model, eight assumptions each with where it fails, and a trade-off table. It also answers the board's two questions: which part of "
         "the prompt becomes a prefix, and where the directory lives and what checking it costs.", SLATE, "slide 3"),
    ]
    y = 106
    for n, asked, answer, col, where in rows:
        box(s, 40, y, 1200, 130, col, tint=0.05, sw=1.6)
        badge(s, 66, y + 28, n, col, r=14)
        fit(s, 92, y + 34, asked, 17, right=1060, fill=INK, weight="bold")
        fit(s, 1224, y + 34, where, 12, left=1070, anchor="end", fill=col, weight="bold")
        flow(s, 92, y + 60, answer, 13, 18, 1216, INK)
        y += 138
    takeaway(s, "You agreed with the direction: a smarter way to know when to fetch and when to recompute. These slides are about what “smarter” has to measure.")
    write(s, out)


# ====================================================================== 2
def fig_02(out):
    s = Svg("Slide 2: the two technical novelties on one page, each with its idea, why it is new against the closest work, what is "
            "already shown and what remains to prove; below them, the model that ties both to every published rule and what stays open")
    shead(s, 2, "The proposal: two technical novelties, and the model that ties them together",
          "Each is a mechanism, not a measurement. For each: the idea, why it is new against the closest work, what is shown, what remains to prove.")
    cols = [
        ("1", "An adaptive token threshold: your token-size condition, priced while serving", OURS_C,
         "At LMCache's lookup, load a hit only if it is LONGER than a threshold computed at that moment from the rate the SSD is delivering to "
         "reads and the bytes already queued on it, against the engine's measured prefill cost. No tuned constant. A declined hit reads as a miss, "
         "so the engine recomputes it and the output is unchanged.",
         "The token-size condition exists, with the threshold FIXED before serving: a token count (LMCache's setting), nominal bandwidth (MTDS), an "
         "offline calibration (py-kvcache). Nobody computes it per hit from the state of the drive; four incumbents name that as future work.",
         f"Llama-2: gives back {fact('−2,859')} of the {fact('+3,373 ± 105')} ms the disk tier costs. Qwen: silent, {fact('+19 ± 11')} ms. A "
         f"fixed-price rule declined {fact('0 of 575')} hits.",
         "Tonight: LMCache's own fixed threshold, live, beside ours on both models. Next: a load that alternates light and heavy phases, where "
         "any fixed threshold is wrong in one phase; a second drive and GPU class.", "slide 4"),
        ("2", "Store admission driven by the measured sign, decided once per engine", GREEN,
         "Store everything while measured reads beat recompute; when they start losing, latch write-on-second-sighting for the rest of the run. "
         "One-way, because admission itself makes reads win again; one shared decision across GPU workers, because a chunk is a hit only if every "
         "worker holds it. The aim is one configuration for both models: open where reads win, closed (and sparing the drive) where they lose.",
         "Second-sighting admission ships in NVIDIA Dynamo and SGLang HiCache, unconditionally, for drive endurance. Nobody ties the write "
         "decision to the measured read-versus-recompute sign; flash caches cannot, because there a miss cannot be recomputed.",
         f"Ungated on Llama-2: parity with no disk tier ({fact('+20 ± 63')} ms) on 73% fewer writes; ungated on Qwen it cost {fact('+1,033 ± 36')}. "
         f"Gated on Qwen: {fact('+14 ± 11')} ms, the gate never closed. Gated on Llama-2: every worker latches, {fact('+368 ± 18')} ms.",
         "The write saving UNDER THE GATE on Llama-2: the re-run saved none, because a declined hit is re-offered and stored again (slide 5). "
         "The fix is to decline the load without hiding the hit from the store path.", "slide 5"),
    ]
    x = 40
    for n, title, col, idea, new, shown, todo, where in cols:
        box(s, x, 108, 590, 430, col, tint=0.04, sw=2.0)
        badge(s, x + 26, 138, n, col, r=14)
        yy = flow(s, x + 50, 134, title, 13.5, 18, x + 574, INK, "bold")
        fit(s, x + 578, 528, where, 10.5, left=x + 450, anchor="end", fill=col, weight="bold")
        y = max(yy or 0, 160) + 4
        for lab, body, c2 in (("THE IDEA", idea, INK), ("NEW BECAUSE", new, INK), ("SHOWN SO FAR", shown, INK), ("TO PROVE", todo, col)):
            label(s, x + 16, y + 10, lab, col, size=10, right=x + 578)
            y = (flow(s, x + 16, y + 28, body, 12, 16, x + 578, c2) or y + 60) + 4
        x += 610
    note(s, 40, 550, 1200, 98,
         "THE MODEL (slide 3, §3 of the proposal) ties both to the literature: every published rule is one inequality with some term frozen, and the "
         "term that cannot be frozen on a shared local SSD is the rate it delivers. OPEN, AND NOT CLAIMED: a rule that declines stops measuring, so "
         "it needs a bounded probe to follow a drive that recovers; and a decision made for one request ignores the delay it imposes on the others. "
         "Both are future work. A learned policy is out of scope.", SLATE, "WHAT TIES THEM TOGETHER, AND WHAT STAYS OPEN", size=12)
    takeaway(s, "One thread: the price of the tier is measured while serving, on both decisions, instead of being fixed before it.")
    write(s, out)


# ====================================================================== 3
def fig_03(out):
    s = Svg("Slide 3: the system model in the board's four letters: vLLM as a waiting and a running queue with parameters B, L, S, G and "
            "our values; a cache hit as a reduction of L; the fetch rule as a proposition with three corollaries; the assumptions and "
            "trade-offs that carry weight; what becomes a prefix and where the directory lives")
    shead(s, 3, "The model behind the method, in the board's four letters",
          "On the board: is there a formal model, with assumptions and trade-offs? It is now §3 of the proposal. This is one page of it.")
    # ------------------------------------------------------------ left: the system
    rows = [("B", f"batch size: the running queue holds at most B requests.  Ours: {fact('B = 4')}"),
            ("L", f"length of prefill.  Ours: {fact('6,770')} tokens on average, at most 8,192"),
            ("S", f"tokens per step, the bound on prefill work in one step.  Ours: {fact('2,048')}"),
            ("G", f"GPU memory for KV.  Ours: {fact('65,536')} tokens, the same on both models")]
    box(s, 40, 108, 580, 172, SLATE, tint=0.05, sw=1.5)
    label(s, 56, 134, "vLLM AS TWO QUEUES: YOUR FOUR LETTERS", SLATE, size=11, right=610)
    y = 158
    for letter, what in rows:
        badge(s, 68, y - 4, letter, SLATE, r=11)
        fit(s, 90, y, what, 12.5, right=612, fill=INK)
        y += 29
    note(s, 40, 292, 580, 158,
         "If the first h tokens are found in a cache, the request enters the running queue with L − h tokens left to prefill. Your two limits "
         "are its two ends. L − h → 0: nothing is left to prefill, so time to first token is the wait plus the LOAD, and the tier's speed is "
         "the whole answer. L → ∞: the attention term dominates and loading wins at any tier speed (LMCache: 256K tokens; py-kvcache: "
         f"{fact('6,203')}). Our prompts sit between the two.", OURS_C, "A CACHE HIT IS A REDUCTION OF L", size=12)
    note(s, 40, 462, 580, 186,
         "Which part of the prompt becomes a prefix? Fixed chunks of 256 tokens from the first token, each keyed by a hash chained over "
         "everything before it: a prefix is the longest run of whole chunks that an earlier request also had. Where is the directory, and what "
         "does checking cost? One dictionary per level (GPU, CPU, SSD), all in DRAM; the SSD holds only the bytes. Measured on LMCache's own "
         f"class: {fact('5.6 µs')} for a one-document hit, {fact('13.6 µs')} for a full prompt. Recomputing ONE chunk takes {fact('77 ms')}.",
         GPU_C, "THE BOARD'S TWO QUESTIONS: PREFIX, DIRECTORY", size=12)
    # ------------------------------------------------------------ right: the proposition
    rrect(s, 640, 108, 600, 104, _blend(OURS_C, 0.10), stroke=OURS_C, sw=2.2, rx=10)
    label(s, 656, 130, "PROPOSITION 1 (§3.5 OF THE PROPOSAL)", OURS_C, size=11, right=1230)
    centered(s, 940, 160, "load the hit iff    t_set + (Q + h·k) / R    <    p·h + a·h²", 18, 650, 1232, INK, "bold")
    centered(s, 940, 184, "h hit tokens  ·  k KV bytes per token  ·  R the rate the tier delivers NOW", 11, 650, 1232, MUTED)
    centered(s, 940, 200, "Q bytes queued ahead on the tier  ·  p prefill cost per token  ·  a its quadratic term", 11, 650, 1232, MUTED)
    cors = [("1a", "Q = 0 and modest h: the hit length CANCELS and the rule is  k / R < p,  a constant per model and drive. "
                   "That is the token-size rule, and why it is silent at our lengths.", SLATE),
            ("1b", "Where k / R > p, loading wins only above  h* = (k/R − p) / a.  With R fixed that is a constant of the machine: "
                   "LMCache's crossover, py-kvcache's calibrated break-even.", GPU_C),
            ("1c", "Otherwise what decides is Q and R, and on a shared drive both move with every request. They have to be read at "
                   "decision time. That is our rule.", OURS_C)]
    y = 224
    for tag, what, col in cors:
        box(s, 640, y, 600, 62, col, tint=0.05, sw=1.4)
        badge(s, 664, y + 31, tag, col, r=13)
        flow(s, 688, y + 25, what, 11.5, 15, 1230, INK)
        y += 70
    note(s, 640, 438, 294, 210,
         "Eight, each with where it fails (§3.4). Three carry the weight. The directory is in DRAM, so checking is free. All GPU workers or "
         "none: a chunk is a hit only if every worker holds its shard, so a decision must be ONE PER ENGINE (we broke this on Sunday and "
         "fixed it: slide 5). One shared device: loads and stores share it, so R depends on our own store policy. Every constant-price "
         "rule drops that one.", SLATE, "ASSUMPTIONS", size=11.5, lh=15)
    note(s, 946, 438, 294, 210,
         "FETCH saves p·h of GPU time; it costs device time and lengthens the queue for every load behind it. STORE buys a possible "
         "future hit; it costs write bandwidth now and drive endurance. MEASURING in-run is right when the drive's state changes; but a "
         "rule that declines stops sampling, so it needs a bounded probe. A LEARNER gains near the rule's margin and pays in queue time "
         "on requests it does not decide.", IO_C, "TRADE-OFFS (§3.6)", size=11.5, lh=15)
    takeaway(s, "Every published rule is Proposition 1 with some term frozen. On a shared local SSD the term that cannot be frozen is R.")
    write(s, out)


# ====================================================================== 4
def fig_04(out):
    s = Svg("Slide 4: novelty 1, a fetch-or-recompute rule priced while serving, set against the token-size condition: at our prompt "
            "lengths the token count cancels and a constant-price rule declined zero of 575 hits; tonight's live test of LMCache's own threshold")
    shead(s, 4, "Novelty 1: your token-size condition, with the threshold measured per hit",
          "LMCache ships the condition with a fixed threshold, with R frozen; MTDS and py-kvcache fix it too. Ours computes it from R and Q at every hit.")
    rrect(s, 40, 108, 1200, 116, _blend(OURS_C, 0.10), stroke=OURS_C, sw=2.2, rx=10)
    centered(s, 640, 136, "load the hit if     t_set + ( Q + h · k ) / R    <    p · h + a · h²", 19, 60, 1224, INK, "bold")
    centered(s, 640, 164, "the same rule, solved for the hit length:     load if   h  >  h*  =  Q / ( R · p − k )     and never when  R · p ≤ k", 15, 60, 1224, OURS_C, "bold")
    centered(s, 640, 186, "h = tokens in the hit  ·  k = KV bytes per token  ·  R = the rate the tier delivers now  ·  Q = bytes queued ahead  ·  p = prefill cost per token  ·  a = the attention term",
             11, 60, 1224, MUTED)
    centered(s, 640, 208, f"Worked from the formula, not measured (Llama-2, drive delivering 3 GB/s): 1 GB queued, load hits above about {fact('2,700')} tokens; "
                          f"3 GB queued, above about {fact('8,000')}; at 0.88 GB/s no length wins.", 11.5, 60, 1224, INK)
    regimes = [("SHORT HITS: FITTED, AND EMPTY", "A fixed cost per load could make a tiny hit not worth loading (LMCache's “short context” remark, sec 8.4). We fitted it on "
                f"{fact('9,485')} Llama-2 and {fact('5,476')} Qwen loads: {fact('+0.80 ms')} and {fact('+0.19 ms')}. The threshold is at most {fact('11 tokens')}, "
                "below the 256-token chunk that is the smallest hit LMCache can serve.", SLATE),
               ("OUR LENGTHS: 1K to 8K TOKENS", "With nothing queued both sides grow in proportion to h, so h CANCELS: load if  k / R < p.  The queue brings "
                "length back: a longer hit spreads the wait over more tokens, the direction you expected. Measured: a two-document hit wins "
                f"{fact('56.3%')} of the time, a one-document hit {fact('50.1%')}; the wait is {fact('+1,078 ms')} per load where every block is "
                f"written, {fact('+270 ms')} under admission.", OURS_C),
               ("VERY LONG CONTEXTS", "The attention term a·h² makes recompute grow faster than the load, so loading wins past a crossover, and there the rule IS a length: "
                f"256K tokens on LMCache's fixed 32 Gbps link; {fact('6,203')} tokens for py-kvcache's 4B model on an idle enterprise NVMe. Prompts of 1K to 80K. "
                "Not our regime.", GPU_C)]
    for i, (t, body, col) in enumerate(regimes):
        note(s, 40 + i * 406, 236, 388, 150, body, col, t, size=11.5, lh=15)
    note(s, 40, 396, 590, 150,
         f"The rule with the drive's nominal bandwidth (3.5 GB/s), at our decision point inside LMCache, one session: it declined "
         f"{fact('0 of 575')} hits. It is always-fetch under another name ({fact('+11 ± 103')} ms against plain disk). Given the MEASURED rate instead, "
         f"it declined {fact('84%')} and tied our rule ({fact('+54 ± 30')} ms). On Qwen it cannot decline at any bandwidth.", IO_C,
         "WE RAN IT (T82, LLAMA-2 ON LMCACHE)")
    note(s, 650, 396, 590, 150,
         "The closest work we know, found this week: py-kvcache (arXiv, 10 Sep 2026; vLLM, a real NVMe, public code) declines an SSD hit below a "
         "break-even length calibrated offline per drive and model. " + quote("Nothing is measured or fitted while serving.") + " Its own limit, in its words: "
         + quote("A static threshold based only on prefix length and device bandwidth cannot distinguish a demand read from a preload that may be hidden by queueing.")
         + " It names the measured version as future work.", PURPLE, "WHO ELSE DECIDES BY LENGTH (SWEEP, 09-20)", size=11.5, lh=15)
    t108 = task("T108")
    if banked("T108"):
        note(s, 40, 556, 1200, 92, str(t108.get("result", ""))[:330], GREEN, "THE TOKEN-SIZE RULE, RUN LIVE (T108, LMCACHE'S OWN SETTING AT 4,096 TOKENS, BOTH MODELS)", size=11.5, lh=15)
    else:
        note(s, 40, 556, 1200, 92,
             "PENDING (it runs tonight; no number until it banks). LMCache's own min_retrieve_tokens at 4,096 tokens, the one value that separates our "
             "two hit sizes, beside LMCache as shipped and our rule, on BOTH models. Passes if the one threshold helps on Llama-2 and hurts on Qwen; "
             "fails if it is harmless on Qwen.", SLATE, "THE TOKEN-SIZE RULE, RUN LIVE (T108)", size=11.5, lh=15)
    takeaway(s, "New: the threshold is computed per hit, while serving. LMCache, Cake, Mooncake and py-kvcache each name that as future work.")
    write(s, out)


# ====================================================================== results that may still be pending
def _pending(s, tid, y0):
    t = task(tid)
    note(s, 40, y0, 1200, 120, str(t.get("passes_if", ""))[:620], GREEN, f"{tid} PASSES IF (registered before the run)", size=12)
    note(s, 40, y0 + 134, 1200, 100, str(t.get("fails_if", ""))[:520], IO_C, f"{tid} FAILS IF", size=12)
    note(s, 40, y0 + 248, 1200, 70, f"Status: {t.get('status', '?')}. Drawn as PENDING because the arms are not banked; no number is shown until they are.", SLATE, size=12)


# ====================================================================== 5
def fig_05(out):
    s = Svg("Slide 5: novelty 2, store admission driven by the fetch rule's measured sign and decided once per engine: the mechanism, the "
            "Qwen half of T102 where the gate stayed open, the Llama half where the latch closed on one of two workers, and the re-run")
    shead(s, 5, "Novelty 2: the write decision follows the measured sign, once per engine",
          "Admission helped on Llama-2 and hurt on Qwen. The gate stores everything until measured reads lose, then latches write-on-second-sighting.")
    note(s, 40, 108, 1200, 92,
         "Why a one-way latch and not a live switch: admission removes the write stream, the drive recovers and reads start winning again, so a gate "
         "that followed the current sign would switch itself off and oscillate. It starts as LMCache ships, watches the last 60 priced hits, and "
         "latches once at least 30 are seen and half of them lose. Second-sighting admission itself is shipped practice (Dynamo, HiCache): the "
         "mechanism is classical, the gate on the measured sign is ours.", OURS_C, "THE MECHANISM", size=12)
    # ------------------------------------------------------------ left: Qwen
    box(s, 40, 212, 590, 250, GREEN, tint=0.05, sw=1.8)
    label(s, 56, 238, "QWEN: THE GATE MUST STAY OPEN. IT DID.", GREEN, size=11, right=620)
    flow(s, 56, 262, f"Plain disk against gated, same session: {fact('+14 ± 11')} ms. The gate priced 627 hits, {fact('0 of 627 lost')}, it never "
                     f"latched, and all {fact('11,882')} store offers were stored, as LMCache ships. Ungated, the same counter cost "
                     f"{fact('+1,033 ± 36')} ms on this model: the failure the gate exists to prevent did not happen.", 12.5, 18, 618, INK)
    fit(s, 56, 440, "REGISTERED BAR: within ±100 ms and never latched.  PASS", 12, right=620, fill=GREEN, weight="bold")
    # ------------------------------------------------------------ right: Llama
    box(s, 650, 212, 590, 250, IO_C, tint=0.05, sw=1.8)
    label(s, 666, 238, "LLAMA-2: IT LATCHED ON ONE OF TWO GPU WORKERS", IO_C, size=11, right=1230)
    flow(s, 666, 262, f"No-disk against gated: {fact('+680 ± 50')} ms, past the registered +500 bar, and the drive wrote {fact('2,677 GB')}. But the "
                      f"arm was not the mechanism. Each worker priced its own reads; their rates froze either side of the break-even "
                      f"({fact('882 and 847')} MB/s against 873). One worker latched and declined {fact('183 of 183')} hits; the other lost "
                      f"{fact('1 of 255')}, never latched, and kept writing every block of chunks the engine could no longer serve.", 12.5, 18, 1228, INK)
    fit(s, 666, 440, "REGISTERED BAR: within ±300 ms, latched, writes ≤ 30%.  FAIL, on a defect", 12, right=1230, fill=IO_C, weight="bold")
    # ------------------------------------------------------------ bottom: the fix and the re-run
    t107 = task("T107")
    if banked("T107"):
        note(s, 40, 476, 1200, 172,
             "THE FIX WORKS: both workers latched, at the same priced hit, and the in-run check passed at 300, 600 and 900 requests. No-disk against "
             f"gated: {fact('+368 ± 18')} ms (first run +680): 68 ms outside the ±300 parity bar, inside the +500 fail bar. REGISTERED VERDICT: INCONCLUSIVE.  "
             f"BUT THE DRIVE WAS NOT SPARED: it wrote {fact('2,105 GB')}, 94% of what it writes when every block is stored, and not because of the warm-up. "
             f"The rule's first read measured {fact('201 MB/s')}; it then declined {fact('215 of 216')} hits and never measured again. A declined hit is "
             "reported to LMCache as a miss, so the engine recomputes it and offers its blocks AGAIN, and the counter reads the re-offer as a second "
             f"sighting: {fact('15,617 of 24,949')} offers stored (ungated, with the rule loading 99% of hits: {fact('4,680 of 16,588')}).  NEXT: decline the "
             "load without hiding the hit from the store path, which is how LMCache's own setting does it; and keep the rule measuring.",
             SLATE, "THE RE-RUN WITH ONE LATCH PER ENGINE (T107): THE LATCH IS FIXED, THE WRITES ARE NOT SAVED YET", size=11.5, lh=15.5)
    else:
        note(s, 40, 476, 1200, 172,
             "The fix: a latch is a fact about the drive, not about a worker, so the first worker to latch publishes it and every other adopts it; "
             "the in-run check now ends an arm whose workers disagree. 31 new tests; it flags Sunday's log correctly.  THE RE-RUN IS PENDING (no "
             "number until it banks).  Passes if the gated arm is within ±300 ms of the no-disk control run beside it, EVERY worker latches, and the "
             "drive writes at most 30% of what it writes when every block is stored. Stated before the run: that write bar will probably be missed, "
             "because the gate needs about seven minutes of full writes before it can know that reads lose.  Fails if the gated arm is more than "
             "500 ms slower, or never latches, or the workers still disagree at the end.",
             SLATE, "ONE DECISION PER ENGINE, AND THE RE-RUN (T107, RUNNING TONIGHT)", size=12, lh=16.5)
    takeaway(s, "New: the store policy follows the fetch rule's own measurement. Shown on Qwen; on Llama-2 the latch now holds and the write saving is the next fix.")
    write(s, out)


# ====================================================================== 6
def fig_06(out):
    s = Svg("Slide 6: FairCache and our two rules drawn on the same vLLM plus LMCache stack: FairCache is a scheduler above the load "
            "path, ours are decisions inside it")
    shead(s, 6, "FairCache and our rules sit at different layers of the same stack",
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


def fig_07(out):
    s = Svg("Slide 8: task T96, the Qwen ladder with the page cache bounded so that reads hit the device")
    shead(s, 7, "New since Monday: the tier still helps on Qwen once reads hit the device",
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


# ====================================================================== 8
def fig_08(out):
    s = Svg("Slide 8: what the next step needs and what each resource buys: a 2 TB NVMe as the second substrate and a week on an A100 server")
    shead(s, 8, "What the next step needs, and what it buys",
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
