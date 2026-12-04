#!/usr/bin/env python3
"""T160 -- THE TERMS AT A BATCH OF EIGHT: slide 4's new column (B = 8, up to 32 offered, the batch held full).

    tools/t160_analysis.py lm_n8 lm_o8 --phase llama|qwen [--part cpu|gpu|ssd|all]

REGISTERED 2026-10-14, before any arm ran (docs/notes/t160_batch_of_eight_2026-10-14.md).

  Why: slide 4's busy and overloaded columns both run B = 4 -- vLLM's own stats read 3.5-3.8 requests running, max 4; overloaded
    only lengthens the line outside the engine -- so the terms paid after admission read alike there. The batch is what moves
    them (Llama-3, T142: recompute +17 to +43 %, the decision +0.24 to +1.13 ms from B = 4 to 8).
  Arms, per session <prefix> (n8 seed 601, o8 seed 602): <prefix><p>c_s32b8 (T156's CPU-load cell), <prefix><p>g_s32b8 (T158's
    GPU-hit cell, with the twin-hit check), and on Llama-2 <prefix>l_s32b8 (T144's SSD cell; <prefix>l_s32b4 beside it when the
    user chose the same-session control before the SSD session started).
  VERDICTS (per model, two valid sessions):
    CPU load   CONFIRMS "a CPU load still saves time at B = 8" if g_after's interval lies wholly above 0 in both sessions; REFUTES
               if wholly below 0 in both; INCONCLUSIVE otherwise (T156's reader, state s32b8). T149's bar (150 / 100) beside it.
    GPU hit    the same on the GPU twins' g_after (T158's reader, state s32b8). VALID only if vLLM's prefix-cache hit share is at
               least 0.242 (tools/t160_twin_hits.py) -- a "hit" twin that missed would read as a cheap miss.
    recompute  CONFIRMS "the price follows the batch" if the mean price per token of each B = 8 CPU arm is more than 5 % above the
               B = 4 reference -- T156's own overloaded CPU arms, the same set-up at B = 4 (lm_k1<p>c_s32b4, lm_k2<p>c_s32b4) -- in
               both sessions; REFUTES if at or below 1.05 x the reference in both; INCONCLUSIVE otherwise.
    SSD load   (Llama-2) with the control: B = 8 minus B = 4, the mean per-token SSD load on loaded hits with no CPU part, 95 %
               interval; CONFIRMS "the SSD load rises with the batch" if wholly above 0 in both sessions; REFUTES if not above 0 in
               either (wholly below, or spanning 0, in both); INCONCLUSIVE otherwise. Without the control: reported beside T144's
               busy cell (655, B = 4, 10-06) and T136's overloaded cell (667), labelled across days; no verdict.
               VALID: banked, the evictor evicted, the device served at least 80 % of the loaded SSD bytes, 15 loaded SSD hits.
    decision   reported (mean / P90 / max per request) beside T156's overloaded CPU arms (the same set-up at B = 4); no verdict.
  SLIDE 4's column: recompute and decision pooled over the two sessions' CPU arms; the SSD load pooled over the two SSD arms; the
    CPU load and the GPU hit as the term's own cost, the arm's mean price minus the saving (the price of the same session's CPU arm
    for the GPU hit), the range over the sessions.
"""
import argparse
import math
import os
import statistics as st
import sys

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(REPO, "tools"))
import five_terms as F       # noqa: E402  (per-request p, the decision, the SSD load and the device share)
import t149_analysis as X    # noqa: E402  (mean_price, _serve_text)
import t156_analysis as K    # noqa: E402  (the CPU-load cell after the wait)
import t158_analysis as Z    # noqa: E402  (the GPU-hit cell after the wait)
import t160_twin_hits as W   # noqa: E402

STATE = "s32b8"
REF_B4 = {"llama": ("lm_k1lc_s32b4", "lm_k2lc_s32b4"), "qwen": ("lm_k1qc_s32b4", "lm_k2qc_s32b4")}   # T156, the same set-up at B = 4
SSD_ACROSS_DAYS = ((655, "T144 busy, B = 4"), (667, "T136 overloaded, B = 4"))
PRICE_RISE = 1.05
MIN_SHARE, MIN_SSD = 0.80, 15
REGISTRATION = __doc__.split("REGISTERED", 1)[1].strip()


def q(v, p):
    return F.quantile(v, p)


def summary(v):
    """(mean, P90, max, n, 95 % half-width of the mean) or None."""
    if not v:
        return None
    hw = 1.96 * st.stdev(v) / math.sqrt(len(v)) if len(v) > 1 else float("nan")
    return st.mean(v), q(v, 0.9), max(v), len(v), hw


def cpu_part(prefix, phase, root=None):
    arm, bad, g, raw, wmed = K.cell(prefix, phase, STATE, root)
    r = F.read(arm, root)
    price = X.mean_price(X._serve_text(arm, root))
    return dict(arm=arm, bad=bad, g=g, raw=raw, wait=wmed, price=price, p=(r["p"] if r else []), tdec=(r["tdec"] if r else []))


def gpu_part(prefix, phase, root=None):
    arm, bad, g, raw = Z.cell(prefix, phase, root, state=STATE)
    bad = list(bad)
    mp = os.path.join(root or REPO, "logs", f"metrics_{arm}.prom")
    word, share = "NONE", None
    if os.path.exists(mp):
        with open(mp, errors="replace") as fh:
            word, share = W.check(fh.read())
    if word != "PASS" and "not banked" not in bad:
        bad.append(f"the twins' prefix-cache hit share is {share if share is None else round(share, 3)} (floor {W.FLOOR}): hit twins missed")
    return dict(arm=arm, bad=bad, g=g, raw=raw, share=share)


def ssd_arm(arm, root=None):
    r = F.read(arm, root)
    if r is None or not os.path.exists(os.path.join(root or REPO, "results", "prefetch_ceiling", f"{arm}.json")):
        return dict(arm=arm, bad=["not banked"], ssd=[], share=None, p=[], tdec=[])
    bad = []
    ev = os.path.join(root or REPO, "logs", f"pagecache_evictor_{arm}.log")
    evlog = ""
    if os.path.exists(ev):
        with open(ev, errors="replace") as fh:
            evlog = fh.read()
    if "PAGECACHE EVICTOR ACTIVE" not in evlog:
        bad.append("the evictor did not run")
    if r["share"] is None or r["share"] < MIN_SHARE:
        bad.append(f"the device served {r['share']} of the loaded SSD bytes (need {MIN_SHARE})")
    if len(r["ssd"]) < MIN_SSD:
        bad.append(f"{len(r['ssd'])} loaded SSD hits (need {MIN_SSD})")
    return dict(arm=arm, bad=bad, ssd=r["ssd"], share=r["share"], p=r["p"], tdec=r["tdec"])


def diff_ci(a, b):
    """(mean(a) - mean(b), lo, hi) with the 95 % interval from the two sides' variances; None under two values a side."""
    if len(a) < 2 or len(b) < 2:
        return None
    d = st.mean(a) - st.mean(b)
    hw = 1.96 * math.sqrt(st.variance(a) / len(a) + st.variance(b) / len(b))
    return d, d - hw, d + hw


def ssd_word(dci):
    if dci is None:
        return None
    return "up" if dci[1] > 0 else "down" if dci[2] < 0 else "flat"


def ssd_verdict(words):
    if len(words) < 2 or any(w is None for w in words):
        return "PENDING"
    if all(w == "up" for w in words):
        return "CONFIRMS -- the SSD load rises with the batch (both sessions)"
    if all(w in ("down", "flat") for w in words):
        return "REFUTES -- the SSD load does not rise with the batch in either session"
    return "INCONCLUSIVE"


def price_word(price, ref):
    if price is None or ref is None:
        return None
    return "up" if price > PRICE_RISE * ref else "flat"


def price_verdict(words):
    if len(words) < 2 or any(w is None for w in words):
        return "PENDING"
    if all(w == "up" for w in words):
        return f"CONFIRMS -- the price follows the batch (more than {PRICE_RISE:.2f} x B = 4's in both sessions)"
    if all(w == "flat" for w in words):
        return "REFUTES -- the price does not rise with the batch"
    return "INCONCLUSIVE"


def reference(phase, root=None):
    """B = 4, the same set-up (T156's overloaded CPU arms): (mean price over the two arms, [p], [tdec])."""
    prices, p, tdec = [], [], []
    for arm in REF_B4[phase]:
        price = X.mean_price(X._serve_text(arm, root))
        if price is not None:
            prices.append(price)
        r = F.read(arm, root)
        if r:
            p += r["p"]; tdec += r["tdec"]
    return (st.mean(prices) if prices else None), p, tdec


def fmt_g(g):
    return f"{g[0]:+.0f} [{g[1]:+.0f}, {g[2]:+.0f}]" if g else "n/a"


def fmt_s(s, nd=0):
    if not s:
        return "n/a"
    f = "{:,.%df}" % nd
    return f"{f.format(s[0])} / {f.format(s[1])}, max {f.format(s[2])} (n = {s[3]:,})"


def span(vals):
    vals = [round(v) for v in vals if v is not None]
    if not vals:
        return "n/a"
    lo, hi = min(vals), max(vals)
    return f"{lo}" if lo == hi else f"{lo}-{hi}"


def report(prefixes, phase, part="all", root=None, out=print):
    out(f"T160 REGISTRATION: {REGISTRATION.splitlines()[0]}")
    ref_price, ref_p, ref_tdec = reference(phase, root)
    cpus = [cpu_part(p, phase, root) for p in prefixes] if part in ("all", "cpu", "gpu") else []
    words = {"cpu": [], "cpu_bar": [], "gpu": [], "gpu_bar": [], "price": [], "ssd": []}
    if part in ("all", "cpu"):
        out(f"\n== CPU load at B = 8 ({phase}): saving per token after the wait; the price; the decision")
        for c in cpus:
            if c["bad"]:
                out(f"  {c['arm']}: INVALID -- {'; '.join(c['bad'])}"); words["cpu"].append(None); words["cpu_bar"].append(None)
                words["price"].append(None); continue
            cost = c["price"] - c["g"][0] if c["price"] is not None else None
            out(f"  {c['arm']}: g_after {fmt_g(c['g'])} us/token on {c['g'][3]} loaded / {c['g'][4]} recomputed (median wait "
                f"{c['wait'] / 1000.0:.1f} s); price {c['price']:.0f} us/token, implied CPU load {cost:.0f}; raw {fmt_g(c['raw'])}")
            words["cpu"].append(K.sign_word(c["g"])); words["cpu_bar"].append(K.bar_word(c["g"]))
            words["price"].append(price_word(c["price"], ref_price))
        out(f"  VERDICT, CPU load: {K.verdict(words['cpu'], 'above0', 'below0')}   |   T149's bar (150 / 100): "
            f"{K.verdict(words['cpu_bar'], 'confirms', 'refutes')}")
        out(f"  VERDICT, recompute follows the batch: {price_verdict(words['price'])} (B = 4 reference "
            f"{ref_price if ref_price is None else round(ref_price)} us/token, {' and '.join(REF_B4[phase])})")
        out(f"  decision at B = 8: {fmt_s(summary([v for c in cpus for v in c['tdec']]), 2)} ms; B = 4, the same set-up: "
            f"{fmt_s(summary(ref_tdec), 2)} ms")
    if part in ("all", "gpu"):
        out(f"\n== GPU hit at B = 8 ({phase}): saving per cached token after the wait (twin-hit floor {W.FLOOR})")
        gpus = [gpu_part(p, phase, root) for p in prefixes]
        for k, gp in enumerate(gpus):
            if gp["bad"]:
                out(f"  {gp['arm']}: INVALID -- {'; '.join(gp['bad'])}"); words["gpu"].append(None); words["gpu_bar"].append(None); continue
            price = cpus[k]["price"] if k < len(cpus) else None
            cost = f"{price - gp['g'][0]:.0f}" if price is not None else "n/a (the session's CPU arm has no price)"
            out(f"  {gp['arm']}: g_after {fmt_g(gp['g'])} us/cached token on {gp['g'][6]} hit / {gp['g'][7]} miss twins; twin-hit share "
                f"{gp['share']:.3f}; implied GPU-hit cost {cost}; raw {fmt_g(gp['raw'])}")
            words["gpu"].append(Z.sign_word(gp["g"])); words["gpu_bar"].append(Z.bar_word(gp["g"]))
        out(f"  VERDICT, GPU hit: {Z.verdict(words['gpu'], 'above0', 'below0')}   |   T149's bar (150 / 100): "
            f"{Z.verdict(words['gpu_bar'], 'confirms', 'refutes')}")
    if part in ("all", "ssd") and phase == "llama":
        out("\n== SSD load at B = 8 (Llama-2): per token, loaded hits with no CPU part (LMCache's timer, the slower rank)")
        for p in prefixes:
            b8, b4 = ssd_arm(f"{p}l_s32b8", root), ssd_arm(f"{p}l_s32b4", root)
            for a in (b8, b4):
                if a["bad"] == ["not banked"] and a is b4:
                    continue
                out(f"  {a['arm']}: " + (f"INVALID -- {'; '.join(a['bad'])}" if a["bad"] else
                                         f"{fmt_s(summary(a['ssd']))} us/token; the device served {a['share']:.2f} of the loaded SSD bytes"))
            if b4["bad"] == ["not banked"]:
                out(f"    no same-session control: beside {SSD_ACROSS_DAYS[0][0]} ({SSD_ACROSS_DAYS[0][1]}) and {SSD_ACROSS_DAYS[1][0]} "
                    f"({SSD_ACROSS_DAYS[1][1]}), across days -- no verdict"); words["ssd"].append("no control"); continue
            dci = diff_ci(b8["ssd"], b4["ssd"]) if not (b8["bad"] or b4["bad"]) else None
            out(f"    B = 8 minus B = 4: " + (f"{dci[0]:+.0f} [{dci[1]:+.0f}, {dci[2]:+.0f}] us/token" if dci else "n/a"))
            words["ssd"].append(ssd_word(dci))
        if words["ssd"] and "no control" not in words["ssd"]:
            out(f"  VERDICT, SSD load: {ssd_verdict(words['ssd'])}")
    if part == "all":
        out("\n== Slide 4's B = 8 column (" + phase + ")")
        ok = [c for c in cpus if not c["bad"]]
        out(f"  recompute: {fmt_s(summary([v for c in ok for v in c['p']]))} us/token")
        out(f"  CPU load: {span(c['price'] - c['g'][0] for c in ok)} us/token (saves {span(c['g'][0] for c in ok)})")
        gpus = [gpu_part(p, phase, root) for p in prefixes]
        pairs = [(cpus[k], g) for k, g in enumerate(gpus) if not g["bad"] and k < len(cpus) and not cpus[k]["bad"]]
        out(f"  GPU hit: {span(c['price'] - g['g'][0] for c, g in pairs)} us/cached token (saves {span(g['g'][0] for _, g in pairs)})")
        out(f"  decision: {fmt_s(summary([v for c in ok for v in c['tdec']]), 2)} ms")
        if phase == "llama":
            ssd = [v for p in prefixes for v in ssd_arm(f"{p}l_s32b8", root)["ssd"]]
            out(f"  SSD load: {fmt_s(summary(ssd))} us/token")
    return words


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("prefixes", nargs="+")
    ap.add_argument("--phase", choices=("llama", "qwen"), required=True)
    ap.add_argument("--part", choices=("all", "cpu", "gpu", "ssd"), default="all")
    ap.add_argument("--root", default=None)
    a = ap.parse_args(argv)
    report(a.prefixes, a.phase, a.part, a.root)
    return 0


if __name__ == "__main__":
    sys.exit(main())
