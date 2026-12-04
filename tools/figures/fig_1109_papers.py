#!/usr/bin/env python3
"""The 11-16 folder's papers section: the three papers Prof. Du shared on 11-05 (reference_papers/profDushare/) -- WaferLLM, which he asked
the group to discuss at the next meeting, and two papers of his group in their submission form (Floodgate, SlackServe). One overview
slide, two on WaferLLM, one each on the group's papers; each says what the paper does, its own headline numbers, and where it sits next
to our load-or-recompute rule (decision 1) and our conditional preload (decision 2).

Every number is the paper's own; every quotation is registered in QUOTES and verified against `pdftotext` output of its PDF (memory:
quotes-verified-at-source; tests/test_fig_1109_papers.py greps each one). q() refuses an unregistered quotation.

    built by tools/figures/fig_1109.py with the rest of the folder (FIGURES), or alone: tools/figures/fig_1109_papers.py <deck>
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

sys.path.insert(1, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))   # tools/ (12-04: tools/ is in subfolders)

import _paths  # noqa: E402,F401 -- every tools/* subfolder on sys.path
from fig_1on1 import INK, MUTED, GRID, GREEN, Svg  # noqa: E402
from fig_0831 import head, write, AMBER, SLATE, PURPLE  # noqa: E402
from fig_0903 import fit, label, footer, para, card  # noqa: E402
from fig_1019 import two_row_header, wrap  # noqa: E402

RED, BLUE = "#c0392b", "#2a78d6"
PDFS = os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))), "reference_papers", "profDushare")

# ------------------------------------------------------------------ the quotations, verified against the PDFs' text
QUOTES = {
    "WaferLLM.pdf": [
        "LLM inference is memory bandwidth-bound.",
        "this concatenate operation leads to highly skewed core utilization on PLMR devices",
        "For models with variable input/output lengths, average values are used to maintain near-peak performance.",
        "Further optimizations for sparse models, such as offloading and sparse attention, are among our future research.",
    ],
    "Floodgate.pdf": [
        "the reactive preemption policy wastes up to 20.8% of all scheduled work recomputing evicted KV state",
        "A small amount of preemption is the optimum, not zero.",
    ],
    "slo_vllm_paper (1).pdf": [
        "Slack is the remaining SLO time margin after accounting the predicted remaining processing time.",
        "Under heavy load, queuing delay can dominate the request latency",
        "Aggregated statistics can hide where these gains and costs occur across heterogeneous SLOs of services",
    ],
}


def q(text):
    """A registered quotation in curly quotes; anything else is refused."""
    if not any(text in v for v in QUOTES.values()):
        raise SystemExit(f"unregistered quotation: {text!r}")
    return "“" + text + "”"


def block(s, x, y, w, title, body, col, size=11, lh=15, tsize=13):
    """A card's title and wrapped body (a string, or a list of paragraphs / bullets); returns the y after it."""
    fit(s, x + 18, y + 24, title, tsize, right=x + w - 10, fill=INK, weight="bold")
    yy = y + 44
    for p in ([body] if isinstance(body, str) else body):
        bullet = p.startswith("- ")
        lines = wrap(p[2:] if bullet else p, size, w - 36 - (12 if bullet else 0))
        if bullet:
            fit(s, x + 18, yy, "•", size, right=x + 30, fill=col, weight="bold")
        para(s, x + 18 + (12 if bullet else 0), yy, lines, size=size, lh=lh, right=x + w - 10, fill=INK)
        yy += lh * len(lines) + 5
    return yy


# ------------------------------------------------------------------ 40: the three papers side by side
ROWS_40 = (
    ("WaferLLM", "He et al., Edinburgh + Microsoft Research; OSDI '25", "How to place and move weights and the KV cache across 850,000 cores of one wafer, so data never travels far",
     "On-chip SRAM only (40 GB on the wafer); nothing reused across requests", "Decode speed per request (time per output token)",
     "The same move-or-recompute cost question, decided once at design time, on one tier, with no queue"),
    ("Floodgate", "Prof. Du's group; submission", "Which requests of an offline batch enter GPU memory, in what order, and how many at once",
     "GPU memory only; an evicted request's KV is re-prefilled", "Makespan of the whole batch",
     "Complementary: decides who enters; never loads evicted KV from a slower tier"),
    ("SlackServe", "Prof. Du's group; submission", "Which waiting request is admitted next, ranked by its SLO slack, and when to preempt",
     "GPU memory only; a preempted request's KV is recomputed", "SLO attainment across service classes",
     "The same queue: it ranks the waiting; decision 2 uses the wait to read a hit"),
)


def fig_40(out):
    s = Svg("Slide 40: the three papers Prof. Du shared on 11-05 side by side -- what each decides, where its KV cache lives, what it "
            "optimizes, and where it sits next to our load-or-recompute rule and conditional preload")
    head(s, "Three papers Prof. Du shared (11-05)", "WaferLLM to discuss at this meeting; Floodgate and SlackServe from the group, in submission form.")
    cols = ((40, 220, "PAPER", ""), (224, 494, "WHAT IT DECIDES", ""), (498, 734, "WHERE KV LIVES", ""), (738, 904, "OBJECTIVE", ""),
            (908, 1240, "NEXT TO OUR WORK", "decision 1: load or recompute; 2: preload"))
    y_end = 164 + 2 * 124 + 84
    two_row_header(s, cols, y_end)
    for i, (name, who, decides, kv, obj, us) in enumerate(ROWS_40):
        y = 164 + i * 124
        fit(s, 40, y, name, 15, right=220, fill=(PURPLE if i == 0 else BLUE), weight="bold")
        para(s, 40, y + 18, wrap(who, 10, 176), size=10, lh=13, right=220, fill=MUTED)
        for (x0, x1), t in zip(((224, 494), (498, 734), (738, 904), (908, 1240)), (decides, kv, obj, us)):
            para(s, x0, y, wrap(t, 13, x1 - x0 - 6), size=13, lh=17, right=x1, fill=INK)
        s.line(40, y + 100, 1240, y + 100, GRID, 0.8)
    yb = y_end + 30
    card(s, 40, yb, 1200, 92, AMBER, tint=0.08)
    fit(s, 58, yb + 26, "What none of the three does", 13, right=1230, fill=INK, weight="bold")
    para(s, 58, yb + 48, wrap("Price loading a cached hit from CPU memory or the SSD against recomputing it, from the state measured at that "
                              "moment; or use a request's wait in the queue to read its hit from a slower tier. Those are decisions 1 and 2.", 12, 1160),
         size=12, lh=16, right=1230, fill=INK)
    footer(s, 694, "All three decide placement or admission; none weighs a load from a slower tier against recomputing the KV.", 15)
    write(s, out)


# ------------------------------------------------------------------ 41: WaferLLM, what it is
PLMR = (("P", "Massive Parallel cores", "850,000 cores on the WSE-2"),
        ("L", "Non-uniform memory Latency", "up to 1,000x between near and far cores"),
        ("M", "Constrained local Memory", "tens of KB to a few MB per core"),
        ("R", "Limited Routing", "fewer than 25 routing paths per core"))
RESULTS_41 = (("End to end, vs SGLang on up to 16 A100s", "10-20x faster"), ("GEMV, vs one A100", "606x faster, 16x more energy-efficient"),
              ("Energy, end to end", "2.5x more efficient"), ("KV cache capacity (shift vs concatenation)", "360-385x more tokens"),
              ("Accelerator utilization", "up to 200x higher"))


def fig_41(out):
    s = Svg("Slide 41: WaferLLM -- LLM inference on a wafer-scale chip: the problem, the PLMR device model, the techniques, and the "
            "paper's headline results")
    head(s, "WaferLLM: LLM inference at wafer scale", "He et al. (Edinburgh, Microsoft Research), OSDI '25, arXiv 2502.04563. The paper Prof. Du asked us to discuss.")
    y0 = 112
    card(s, 40, y0, 380, 300, SLATE, tint=0.05)
    block(s, 40, y0, 380, "The problem", [
        "Decode is dominated by matrix-vector products and limited by memory bandwidth: " + q("LLM inference is memory bandwidth-bound."),
        "A wafer-scale chip (Cerebras WSE-2: 850,000 cores, 40 GB of on-chip SRAM, 22 PB/s) has that bandwidth, but GPU-era systems assume "
        "shared memory and use a mesh of cores poorly."], SLATE, size=13, lh=18)
    card(s, 440, y0, 380, 300, PURPLE, tint=0.05)
    fit(s, 458, y0 + 24, "The device model: PLMR (“Plummer”)", 13, right=810, fill=INK, weight="bold")
    for k, (letter, name, what) in enumerate(PLMR):
        yy = y0 + 62 + k * 58
        fit(s, 458, yy + 6, letter, 26, right=490, fill=PURPLE, weight="bold")
        fit(s, 498, yy - 6, name, 12, right=810, fill=INK, weight="bold")
        fit(s, 498, yy + 12, what, 11, right=810, fill=MUTED)
    card(s, 840, y0, 400, 300, BLUE, tint=0.05)
    block(s, 840, y0, 400, "How", [
        "- Prefill splits tensors along both mesh axes; decode replicates the sequence dimension",
        "- Weights placed once for decode; no transposes on the critical path",
        "- Shift-based KV cache: new KV spread across cores, not piled on one",
        "- MeshGEMM (cyclic shift + interleave) and MeshGEMV (K-tree allreduce)",
        "- Core counts per phase autotuned offline"], BLUE, size=13, lh=18)
    yr = y0 + 322
    label(s, 40, yr, "THE PAPER'S HEADLINE RESULTS", MUTED, size=10, right=600)
    for k, (what, val) in enumerate(RESULTS_41):
        yy = yr + 26 + k * 28
        fit(s, 40, yy, what, 13, right=600, fill=INK)
        fit(s, 610, yy, val, 15, right=1000, fill=GREEN, weight="bold")
        s.line(40, yy + 9, 1000, yy + 9, GRID, 0.6)
    fit(s, 40, yr + 26 + 5 * 28 + 6, "Models: LLaMA3-8B and LLaMA2-13B in full; layer subsets of CodeLLaMA-34B and QWen2-72B. Metric: tokens per second per request.", 11, right=1240, fill=MUTED)
    footer(s, 694, "WaferLLM wins by placing data so it never travels far: a placement-first design for one very large memory tier.", 15)
    write(s, out)


# ------------------------------------------------------------------ 42: WaferLLM next to our work
def fig_42(out):
    s = Svg("Slide 42: WaferLLM next to our work -- the trade-offs it shares with decisions 1 and 2, where it differs, and questions for "
            "the discussion")
    head(s, "WaferLLM and our work: the same trade-offs, on one tier", "Where its design choices meet our per-hit decisions, and where the setting is simply different.")
    y0 = 112
    card(s, 40, y0, 590, 326, GREEN, tint=0.05)
    block(s, 40, y0, 590, "The same trade-offs", [
        "- Move once or pay every time: re-placing weights once between prefill and decode beats repeated transposes (Sec. 4.2). Decision 1 "
        "makes the same comparison for every hit, at run time.",
        "- A fixed cost plus bytes: its per-hop and per-stage latency model, and small transfers bound by latency rather than bandwidth "
        "(Sec. 7.2), match our read model t0 + bytes / R_S.",
        "- Hide data movement behind other work (the P property); decision 2 hides SSD reads in the queue wait.",
        "- Placement skew: " + q("this concatenate operation leads to highly skewed core utilization on PLMR devices") + "; our pinned "
        "preloads starved LMCache's stores in a small CPU tier."], GREEN, size=13, lh=18)
    card(s, 650, y0, 590, 326, SLATE, tint=0.05)
    block(s, 650, y0, 590, "Where it differs", [
        "- One tier: everything sits in on-chip SRAM; no CPU or SSD tier, no KV reused across requests. " +
        q("Further optimizations for sparse models, such as offloading and sparse attention, are among our future research."),
        "- No queue: it measures each request's decode speed, so there is no wait for a preload to hide in.",
        "- Tuned offline: " + q("For models with variable input/output lengths, average values are used to maintain near-peak performance.") +
        " That suits a stable, single-tenant chip; our shared-SSD runs are where an offline estimate fails."], SLATE, size=13, lh=18)
    yq = y0 + 344
    card(s, 40, yq, 1200, 176, AMBER, tint=0.08)
    block(s, 40, yq, 1200, "To discuss", [
        "1. If recomputing becomes much cheaper than reading (wafer-scale decode, or newer GPUs), does loading a cached prefix still pay, and "
        "is the measured prefill cost p enough to capture that shift?",
        "2. When models outgrow on-chip memory, attached memory becomes a slower tier: does the load-or-recompute question return at the "
        "wafer's edge, priced the way decision 1 prices it?",
        "3. Should we present our price terms (p, R_S, W_S, t0, R_C) as a named device model for GPU + CPU + SSD, as PLMR is for wafers?"],
        AMBER, size=13, lh=18)
    footer(s, 694, "WaferLLM decides the move-or-recompute question once, at design time, on one tier; we decide it per hit, at run time, on three.", 15)
    write(s, out)


# ------------------------------------------------------------------ 43: Floodgate
def fig_43(out):
    s = Svg("Slide 43: Floodgate (Prof. Du's group) -- scheduling offline LLM batch inference: the problem, the three changes to vLLM's "
            "scheduler, the paper's results, and where it sits next to our work")
    head(s, "Floodgate: offline batch inference without the preemption tax",
         "Prof. Du's group, submission. vLLM v0.11.0 on one A100-PCIe-40GB; Llama-3.1-8B, Qwen3-8B, Gemma-3-4B; 40,000 ShareGPT requests.")
    y0 = 112
    card(s, 40, y0, 400, 440, BLUE, tint=0.05)
    block(s, 40, y0, 400, "The problem and the design", [
        "Offline batches (synthetic data, distillation, LLM-as-judge) know every request up front and care only about the makespan, but vLLM "
        "schedules them like online traffic: " + q("the reactive preemption policy wastes up to 20.8% of all scheduled work recomputing evicted KV state"),
        "- Batch size from GPU memory over the mean request length",
        "- Long-decode requests first, so every step mixes prefill and decode",
        "- An admission gate: admit only while the live KV plus the request's need fits under a threshold E (tuned offline)"], BLUE, size=13, lh=18)
    card(s, 460, y0, 360, 440, GREEN, tint=0.05)
    fit(s, 478, y0 + 24, "The paper's results (ShareGPT, 8B)", 13, right=810, fill=INK, weight="bold")
    for k, (what, val) in enumerate((("End to end", "2,591 -> 2,129 s"), ("", "17.8% faster"), ("Preempted tokens", "3.96M -> 0.66M"),
                                      ("Across models and datasets", "11.4% faster on average"), ("Best single cell", "up to 19.6%"))):
        yy = y0 + 62 + k * 34
        fit(s, 478, yy, what, 12, right=650, fill=INK)
        fit(s, 640, yy, val, 13, right=810, fill=GREEN, weight="bold")
    para(s, 478, y0 + 250, wrap(q("A small amount of preemption is the optimum, not zero.") + " Neither extreme wins, as neither always-load "
                                "nor always-recompute wins for us.", 13, 324), size=13, lh=18, right=810, fill=INK)
    card(s, 840, y0, 400, 440, AMBER, tint=0.06)
    block(s, 840, y0, 400, "Next to our work", [
        "- Same trade-off: keeping the GPU busy against recomputing KV; both decide at admission, in vLLM's waiting-queue loop",
        "- It never loads evicted KV from a slower tier: no CPU or SSD tier, no LMCache; recompute is forced, not chosen",
        "- Its gate is static; a gate driven by measured state is left open (Appendix E)",
        "- Complementary: it decides who enters GPU memory, decision 1 decides how an admitted hit gets its KV",
        "To ask: keep evicted KV in LMCache and let decision 1 price reloading it against re-prefilling it?"], AMBER, size=13, lh=18)
    footer(s, 694, "Floodgate cuts recomputation by admitting less; decision 1 cuts it by loading what is cheaper to load.", 15)
    write(s, out)


# ------------------------------------------------------------------ 44: SlackServe
def fig_44(out):
    s = Svg("Slide 44: SlackServe (Prof. Du's group) -- slack-aware scheduling for heterogeneous latency SLOs: the mechanism, the paper's "
            "results, and where it sits next to our work")
    head(s, "SlackServe: slack-aware scheduling for heterogeneous latency SLOs",
         "Prof. Du's group, submission. vLLM, Llama-2-7B/13B on one A100-40GB; ShareGPT, LongBench and CNN/DailyMail mixes; SLO classes.")
    y0 = 112
    card(s, 40, y0, 400, 440, BLUE, tint=0.05)
    block(s, 40, y0, 400, "The mechanism", [
        q("Slack is the remaining SLO time margin after accounting the predicted remaining processing time."),
        "- Deadlines per request: TTFT = arrival + M x the prompt's low-load first-token time; end-to-end adds the output",
        "- Step time fitted offline (a fixed cost plus prefill and decode terms)",
        "- Three lanes, re-scored every pass: overdue requests first, then least slack first, then hopeless ones",
        "- Optional rescue: preempt decode requests that can afford it (their KV is recomputed)"], BLUE, size=13, lh=18)
    card(s, 460, y0, 360, 440, GREEN, tint=0.05)
    fit(s, 478, y0 + 24, "The paper's results", 13, right=810, fill=INK, weight="bold")
    for k, (what, val) in enumerate((("TTFT attainment, four mixes", "43.1 / 39.2 / 41.3 / 40.3%"), ("best baseline", "38.1 / 27.2 / 37.8 / 32.8%"),
                                      ("gain", "+3.5 to +12.0 points"), ("p99 end-to-end violation", "-76.6 to -100% vs SJF"),
                                      ("Scheduling overhead", "within 0.13 ms of FCFS"))):
        yy = y0 + 62 + k * 34
        fit(s, 478, yy, what, 12, right=640, fill=INK)
        fit(s, 640, yy, val, 12, right=810, fill=GREEN, weight="bold")
    para(s, 478, y0 + 250, wrap("It reports SLO attainment, not means: " + q("Aggregated statistics can hide where these gains and costs occur across heterogeneous SLOs of services"),
                                13, 324), size=13, lh=18, right=810, fill=INK)
    card(s, 840, y0, 400, 440, AMBER, tint=0.06)
    block(s, 840, y0, 400, "Next to our work", [
        "- Same premise: " + q("Under heavy load, queuing delay can dominate the request latency") + "; we measure 60-93% of TTFT as the wait",
        "- It uses the wait passively, by ranking; decision 2 uses it to read the hit from the SSD",
        "- No CPU or SSD tier; its prices are fitted offline, like our Mooncake-style baseline",
        "- Our headline is mean TTFT; expect the attainment question",
        "To ask: should a hit's deadline count the whole prompt or only the uncached part, and could slack be a preload's budget?"], AMBER, size=13, lh=18)
    footer(s, 694, "SlackServe decides who goes next; decision 1 makes each admission cheaper, and decision 2 uses the wait that ranking creates.", 15)
    write(s, out)


PAPER_FIGURES = (("40_papers_prof_du_shared", fig_40), ("41_waferllm", fig_41), ("42_waferllm_and_our_work", fig_42),
                 ("43_floodgate", fig_43), ("44_slackserve", fig_44))


def main(argv):
    deck = argv[1] if len(argv) > 1 else os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))), "slides", "11162026")
    os.makedirs(os.path.join(deck, "svg"), exist_ok=True)
    for name, fn in PAPER_FIGURES:
        fn(os.path.join(deck, "svg", name + ".svg")); print("wrote", name)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
