#!/usr/bin/env python3
"""T144 -- the coin on Llama-2 at a light load: does the gap between loading and recomputing close when the drive is idle?

    tools/t144_analysis.py lm_m1               (one session: PENDING)
    tools/t144_analysis.py lm_m1 lm_m2         (both: the registered verdict)

REGISTERED 2026-10-06, before any arm ran (docs/notes/t144_llama2_light_coin_2026-10-06.md).

Why. Llama-2 is the one model on which recompute beats loading at the anchor load: by 188, 249, 345 and 465 us per hit token
  in T136's four B=4 cells of these lengths (hits with SSD chunks; mean 312). A long-hit Llama-2 arm writes about 1 GB/s to
  the tier's drive, and its slow loads are the drive under that stream. With the drive idle the model's per-token costs put a
  load near the drive's floor (86 us) against 105-144 to recompute at batch 1.

  Cells per session (3), B=4, the page cache evicted in every arm (every load reads the device):
    s light  -- hits 1,536 / 3,328, one request in flight, issued at least 8 s apart (data/sched/light_p8.json), 400 requests
    l light  -- hits 3,328 / 6,656, the same schedule, 400 requests
    l anchor -- T136's cell (stoch_a, up to 8 offered), 1,000 requests: the CONTROL beside the treatment
  g = (mean TTFT(loaded) - mean TTFT(recomputed)) / mean hit tokens, on hits with SSD chunks; interval from d +/- 1.96 se.
  CONFIRMS "on Llama-2 the gap closes when the load is light": in BOTH sessions both light cells have g wholly below
    G_BAR = +130 us per token (under every anchor estimate of T136 and less than half their mean) AND the control's d is not
    wholly below zero.
  A FLIP is reported for a light cell whose interval is wholly below zero (loading faster) -- the strong form, not required.
  REFUTES it: in BOTH sessions both light cells have g wholly above G_BAR (the gap at a light load is the anchor's).
  INCONCLUSIVE otherwise -- including a control wholly below zero (then the anchor is not what T136 measured and the
    comparison has no reference).
  Power: T136's anchor arms had d / se of 2.1 to 4.6 at 1,000 requests and 1.4 to 3.3 at 400, so the control keeps 1,000
    and is asked only not to contradict T136; a light arm has no waiting in its TTFT and 400 requests give about 100 SSD hits
    per coin side.
  Reported, not judged: what LMCache's own retrieve cost per token on the loaded SSD hits (the drive's floor is 86 us), the
    recompute price the engine read, the device's share of the loaded bytes.
  VALID per arm as T136's coin arm (banked, the rule and coin banners, measure mode, the worker deciding nothing, a fresh
    split, p within 100-1,000, both coin sides present, the feed joined) AND at least 15 SSD hits per coin side AND the
    loads were the device's (the evictor evicted; the device read at least 0.8 of the SSD bytes the coin's loads retrieved).
"""
from __future__ import annotations

import argparse
import os
import statistics as st
import sys

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(REPO, "tools"))
import t136_analysis as A  # noqa: E402
import t143_analysis as D  # noqa: E402  (SSD rows, the device share, the evictor's log, the retrieve cost)

G_BAR = 130.0                       # us per hit token
T136_ANCHOR_G = (188, 249, 345, 465)
LIGHT, ANCHOR = "s1", "s8"

REGISTRATION = __doc__.split("REGISTERED", 1)[1].strip()


def cells(prefix):
    """[(arm, length, workload, load, B)] -- the runner's three cells."""
    return [(f"{prefix}s_{LIGHT}b4", "s", "hiloc4800S", LIGHT, 4), (f"{prefix}l_{LIGHT}b4", "l", "hiloc4800L", LIGHT, 4),
            (f"{prefix}l_{ANCHOR}b4", "l", "hiloc4800L", ANCHOR, 4)]


def gap(rows):
    """(g, g_lo, g_hi, d, d_lo, d_hi, n_loaded, n_recomputed) in us per token and ms, or None under MIN_SSD per side."""
    x = D.diff(rows)
    if x is None:
        return None
    d, lo, hi, nh, nt, g = x
    tok = st.mean(n for _, _, n in rows)
    return g, 1000.0 * lo / tok, 1000.0 * hi / tok, d, lo, hi, nh, nt


def light_state(x):
    """'flip' (loading faster) / 'closed' (g wholly below G_BAR) / 'anchor-like' (wholly above) / 'unresolved' / None."""
    if x is None:
        return None
    if x[5] < 0:
        return "flip"
    if x[2] < G_BAR:
        return "closed"
    return "anchor-like" if x[1] > G_BAR else "unresolved"


def control_state(x):
    """'above' (recompute faster, as T136) / 'below' (loading faster: no reference) / 'open' / None."""
    if x is None:
        return None
    return "above" if x[4] > 0 else ("below" if x[5] < 0 else "open")


def verdict(sessions):
    """sessions: [{"s": light state, "l": light state, "control": control state}] -> (word, reasons)."""
    reasons = [f"session {k}: s light {s.get('s')}, l light {s.get('l')}, the control {s.get('control')}" for k, s in enumerate(sessions, 1)]
    if not sessions or any(s.get("s") is None or s.get("l") is None or s.get("control") is None for s in sessions):
        return "INCONCLUSIVE", reasons + ["a cell has too few SSD hits or did not bank"]
    if any(s["control"] == "below" for s in sessions):
        return "INCONCLUSIVE", reasons + ["a control is wholly below zero: the anchor is not what T136 measured"]
    closed = all(s[k] in ("closed", "flip") for s in sessions for k in ("s", "l"))
    if closed:
        flips = sum(s[k] == "flip" for s in sessions for k in ("s", "l"))
        return ("CONFIRMS -- on Llama-2 the gap closes when the load is light"
                + (f"; loading is FASTER in {flips} of {2 * len(sessions)} light cells (a flip)" if flips else "")), reasons
    if all(s[k] == "anchor-like" for s in sessions for k in ("s", "l")):
        return "REFUTES -- at a light load the gap is the anchor's", reasons
    return "INCONCLUSIVE", reasons


def session(prefix, root=None, out=print):
    arms = [A.read_arm(c, root) for c in cells(prefix)]
    _, bad = A.validity(arms)
    states = {}
    for r in arms:
        if not r["banked"]:
            continue
        rows = D.ssd_rows(r)
        x = gap(rows)
        if x is None:
            bad.append(f"{r['arm']} has fewer than {D.MIN_SSD} SSD hits on a coin side")
        if not D.evictor_evicted(r["arm"], root):
            bad.append(f"{r['arm']}: the page-cache evictor did not run or evicted nothing -- its loads may be memory copies")
        ds = D.device_share(r, root)
        if ds is None:
            bad.append(f"{r['arm']}: the device share is unknown")
        elif ds[2] < D.DEVICE_SHARE_FLOOR:
            bad.append(f"{r['arm']}: the device read {ds[0] / 1e9:.1f} of the {ds[1] / 1e9:.1f} GB of SSD bytes the coin loaded ({ds[2]:.2f} < {D.DEVICE_SHARE_FLOOR})")
        light = r["load"] == LIGHT
        if light:
            states[r["len"]] = light_state(x)
        else:
            states["control"] = control_state(x)
        us = D.retrieve_us_per_token(r, root)
        out(f"  {r['arm']:<14} {'light ' if light else 'anchor'} p {r['sched']['p_us']:>4} us/token  SSD hits: "
            + ("-" if x is None else f"g {x[0]:+5.0f} [{x[1]:+.0f}, {x[2]:+.0f}] us/token   d {x[3]:+7,.0f} [{x[4]:+,.0f}, {x[5]:+,.0f}] ms ({x[6]}/{x[7]})")
            + "   device share " + ("?" if ds is None else f"{ds[2]:.2f}")
            + "   retrieve " + ("-" if us is None else f"{us:.0f} us/token (median)")
            + (f"   -> {states[r['len']]}" if light else f"   -> the control: {states['control']}"))
    word = "VALID" if not bad else "INVALID"
    out(f"== {prefix}: {word}" + ("" if not bad else "\n   " + "\n   ".join(bad)))
    return word, states


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("prefixes", nargs="+")
    ap.add_argument("--root", default=None, help="a copy of results/ and logs/; default: this repository")
    a = ap.parse_args(argv)
    print("(T144) REGISTERED " + REGISTRATION + "\n")
    print(f"the bar: +{G_BAR:.0f} us per hit token; T136's anchor cells at B=4: " + ", ".join(f"+{g}" for g in T136_ANCHOR_G)
          + f" (mean {st.mean(T136_ANCHOR_G):.0f})")
    sessions, valid = [], True
    for p in a.prefixes:
        word, states = session(p, a.root)
        valid = valid and word == "VALID"
        sessions.append(states)
    v, reasons = verdict(sessions)
    if len(a.prefixes) < 2:
        v = "PENDING (one session; the verdict needs both)"
    print(f"\nVERDICT: {v if valid else 'NOT JUDGED -- a session is INVALID'}")
    for r in reasons:
        print("  " + r)
    return 0


if __name__ == "__main__":
    sys.exit(main())
