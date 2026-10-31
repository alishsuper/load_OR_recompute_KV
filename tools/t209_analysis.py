#!/usr/bin/env python3
"""T209 -- a replicate of T208's up-to-8 pair on Llama-3: the rule alone beside the gated timing choice (pin 0.5), session p7.

    tools/t209_analysis.py

REGISTERED 2026-10-31, before any arm ran (docs/notes/t209_up8_replicate_2026-10-31.md).

  T208's runner unchanged, its two up-to-8 cells only (RLKV_T167_CELLS="tz_s8b4 tw_s8b4"): Llama-3-8B TP=2, B = 4, 1,000 requests,
  stoch_a, our copy; z the rule alone, w + the gated timing choice with the plain preload's pin (T199's env). Session p7, forward (z
  first, as n7 ran). Per request joined by id, ms. Why: T208's o7 rule-alone arm at up to 8 froze on a 170 MB/s first read and
  recomputed 701 hits (7.01 s against n7's 4.79), so T208's up-to-8 two-run gain (1.66 s) is not the gain to show.
  (1) "The timing choice takes the gain" (T199's bar (1), on this one session): CONFIRMS if (w - z) < -300 ms; REFUTES if >= -300.
  Stated before the run, for the slide: slide 21's up-to-8 "+ TIMING" and "GAIN" cells are the means over the CLEAN pairs, n7 and p7
  (each gain its own session's z - w); o7 is reported beside, not pooled, unless p7's rule arm stalls the same way (its SSD loads
  under 10 or its held SSD rate under 500 MB/s), in which case the cells are n7's alone and T209 is a line in the note.
  Expectation: (1) CONFIRMS, w - z near n7's -534 ms; w near 4.24 s.
"""
import argparse
import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import t208_analysis as T208  # noqa: E402  (load_session; read, never extended)

REGISTRATION = __doc__.split("REGISTERED", 1)[1].strip()
BAND = 300.0
STATE = "s8b4"
CLEAN, BESIDE, NEW = ("lm_n7",), ("lm_o7",), "lm_p7"


def stalled(prefix, root=None):
    """True if the rule-alone arm froze on a slow first read: fewer than 10 SSD loads, or a held SSD rate under 500 MB/s; None if absent."""
    p = os.path.join(root or os.getcwd(), "logs", f"serve_lmcache_{prefix}tz_{STATE}.log")
    if not os.path.exists(p):
        return None
    with open(p, errors="replace") as fh:
        text = fh.read()
    loads = len(re.findall(r"RLKV-DEC req=\S+ .*?class=all ", text))
    rates = [int(x) for x in re.findall(r"RLKV-DEC req=\S+ .*?rS_mbps=(\d+) ", text) if int(x) > 0]
    held = sorted(rates)[len(rates) // 2] if rates else 0
    return loads < 10 or held < 500


def single(d):
    if d is None:
        return "PENDING"
    return "CONFIRMS" if d < -BAND else "REFUTES"


def report(root=None, out=print):
    out(f"T209 REGISTRATION: {REGISTRATION.splitlines()[0]}")
    rows = {}
    for pfx in CLEAN + BESIDE + (NEW,):
        s = T208.load_session(pfx, STATE, root)
        if s["bad"]:
            out(f"  {pfx}: INVALID or not banked -- {'; '.join(s['bad'])}"); continue
        m = s["means"]; rows[pfx] = (m["z"], m["w"], s["dw"][0])
        out(f"  {pfx}: mean TTFT z {m['z']:,.0f} | w {m['w']:,.0f} ms; w - z {s['dw'][0]:+,.0f} [{s['dw'][1]:+,.0f}, {s['dw'][2]:+,.0f}]; "
            f"the rule arm stalled: {stalled(pfx, root)}")
    v = single(rows[NEW][2] if NEW in rows else None)
    out(f"VERDICT (1, p7, up to 8 offered) the timing choice takes the gain (w - z < -{BAND:.0f}): {v}")
    pooled = [p for p in CLEAN + (NEW,) if p in rows and not (p == NEW and stalled(p, root))]
    if pooled:
        w = sum(rows[p][1] for p in pooled) / len(pooled) / 1e3
        g = sum(rows[p][0] - rows[p][1] for p in pooled) / len(pooled) / 1e3
        out(f"  slide 21's up-to-8 cells, over the clean pairs {', '.join(pooled)}: + timing {w:.2f} s | gain {g:.2f} s"
            + "".join(f"; beside, {p}: gain {(rows[p][0] - rows[p][1]) / 1e3:.2f} s (stalled rule arm, not pooled)" for p in BESIDE if p in rows))
    return v


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--root", default=None)
    a = ap.parse_args(argv)
    report(a.root)
    return 0


if __name__ == "__main__":
    sys.exit(main())
