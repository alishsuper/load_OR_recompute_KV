#!/usr/bin/env python3
"""T179 -- the waiting queue on Llama-3: T165's measurement and T171 / T172's off-GPU readings on Llama-3-8B's arms.

    tools/t179_analysis.py lm_k9 lm_m9

REGISTERED 2026-10-18, before any arm ran (docs/notes/t177_t179_llama3_2026-10-18.md).

  Arms <prefix>ta_s8b4 (every hit loaded at admission) and <prefix>tf_s8b4 (the same + T150's preload at arrival): Llama-3-8B TP=2,
  the busy load, B = 4, 1,000 requests, the page cache evicted, our copy (scripts/t179_llama3_queue.sh).
  T165's bars unchanged (tools/t165_analysis.py, the letter t): (1) the wait hides the SSD load -- CONFIRMS if SEEN <= 0.25 x T_SSD
    in both sessions, REFUTES if >= 0.75 in both; (2) slide 12's model predicts the seen time -- CONFIRMS if SEEN - PREDICTED within
    +/- 0.10 x T_SSD in both, REFUTES if wholly above.
  T171's gate unchanged (tools/t171_t172_analysis.py): the defer pilot may be proposed on Llama-3 only if UB >= 300 ms in both
    sessions. T172's verdict unchanged: the window is a preload queue -- CONFIRMS if SEEN - PRED_Q within +/- 0.10 x T_SSD in both.
  Reported beside them: Llama-2 (T165, T171: UB 484 / 518 ms) and Qwen2.5 (T169, T171: UB 4 / 3 ms).
"""
import argparse
import os
import statistics as st
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import t165_analysis as H     # noqa: E402  (report: T165's verdicts, the letter as the phase)
import t171_t172_analysis as Q  # noqa: E402  (read_arm, t171, t172, word172, verdict)

REGISTRATION = __doc__.split("REGISTERED", 1)[1].strip()
LETTER = "t"


def queue(prefixes, root=None, out=print):
    ubs, words = [], []
    for p in prefixes:
        try:
            a = Q.read_arm(p, LETTER, root)
        except (OSError, KeyError, ValueError) as exc:
            out(f"  {p}: not readable ({exc!r})"); ubs.append(None); words.append(None)
            continue
        rows, ub = Q.t171(a)
        r = Q.t172(a, p, LETTER, root)
        out(f"  {p}: T171 UB {ub:,.0f} ms ({sum(1 for x in rows if x[1])} opportunities of {len(rows)} not-ready admissions); preloads "
            f"ahead at arrival mean {st.mean(a['ahead']) if a['ahead'] else 0:.1f}; T172 agreement {r['agree']:.0%}" if r["agree"] is not None else "")
        ubs.append(ub)
        words.append(Q.word172(r["d_q"], r["tssd"]) if r["d_q"] else None)
    gate = len(ubs) == 2 and all(u is not None and u >= Q.BAR_MS for u in ubs)
    out(f"T171 GATE (Llama-3): {'OPEN -- the defer pilot may be proposed' if gate else 'CLOSED'} "
        f"(UB {', '.join('-' if u is None else f'{u:,.0f}' for u in ubs)} ms against {Q.BAR_MS:.0f}; Llama-2 484 / 518, Qwen2.5 4 / 3)")
    out(f"T172 VERDICT (Llama-3), the window is a preload queue: {Q.verdict(words, 'within', 'outside')}")
    return ubs, words


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("prefixes", nargs="+")
    ap.add_argument("--root", default=None)
    a = ap.parse_args(argv)
    H.report(a.prefixes, a.root, phase=LETTER, registration="T179 REGISTERED " + REGISTRATION.splitlines()[0])
    queue(a.prefixes, a.root)
    return 0


if __name__ == "__main__":
    sys.exit(main())
