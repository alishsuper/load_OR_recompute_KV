#!/usr/bin/env python3
"""T102 analysis -- one configuration for both models: gated store admission on LMCache.

Registered in data/task_queue.json (T102) and printed before any number. Second minus first; NEGATIVE = second faster.
  Qwen   tQ = q_disk -> q_gated       PASSES if |tQ| <= 100 ms AND the gate never latched (the ungated counter cost +1,033
                                      here, T53). FAILS if tQ > +300 ms or the gate latched. Otherwise INCONCLUSIVE.
  Llama  tL = l_cpuonly -> l_gated    PASSES if |tL| <= 300 ms (T85's parity bar) AND the gate latched AND device writes
                                      <= 30% of T76's store-all disk arm (cross-session, stated). FAILS if tL > +500 ms
                                      or the gate never latched. Otherwise INCONCLUSIVE, with the missed bar named.
  T102 PASSES iff both halves pass. Each half is a finding on its own.

Usage: t102_analysis.py LMP [--store-all-gb 2232]        (LMP = the arm prefix, e.g. lm_g1)
"""
import argparse
import json
import math
import re
import statistics as st
import sys

Q_TIE_MS, Q_FAIL_MS = 100.0, 300.0
L_PARITY_MS, L_FAIL_MS = 300.0, 500.0
WRITE_SHARE = 0.30


def counters(text):
    """The hook's counters at their maxima across processes and stats lines."""
    out = {}
    for k in ("admit_offers", "admit_declined", "admit_stored", "admit_gate_shadow", "admit_gate_lose", "admit_gate_latched",
              "admit_gate_latched_at", "admit_gate_passthrough", "admit_gate_shadow_after", "admit_gate_lose_after",
              "wait_decisions", "wait_defer", "wait_fetch", "wait_svc_mbps"):
        v = [int(x) for x in re.findall(r"\b%s=(\d+)" % k, text)]
        out[k] = max(v) if v else 0
    return out


def rank_latches(text):
    """T102b: {process: latched} from each WORKER process's LAST stats line that carries store offers. Under TP > 1 every
    rank runs the hook in its own process; counters() takes maxima, so 'latched' there means 'at least one rank did'. On
    09-20 rank 1 latched and rank 0 never did -- half the write stream went on for chunks the engine could not serve."""
    last = {}
    for line in text.splitlines():
        if "gate stats:" not in line:
            continue
        m = re.search(r"\((\w+) pid=(\d+)\)", line)
        who = f"{m.group(1)}:{m.group(2)}" if m else "main"
        kv = dict(re.findall(r"\b(\w+)=(\d+)", line))
        if int(kv.get("admit_offers", 0)) > 0:
            last[who] = bool(int(kv.get("admit_gate_latched", 0)))
    return last


def ranks_disagree(text):
    r = rank_latches(text)
    return len(set(r.values())) > 1


def qwen_verdict(t_ms, latched):
    if latched:
        return "FAIL", "the gate LATCHED on Qwen: it read a substrate where reads win as one where they lose"
    if t_ms > Q_FAIL_MS:
        return "FAIL", f"the gated arm costs {t_ms:+.0f} ms over plain disk with the gate open: the mechanism is not free"
    if abs(t_ms) <= Q_TIE_MS:
        return "PASS", f"gate open for the whole run and {t_ms:+.0f} ms vs plain disk (the ungated counter cost +1,033, T53)"
    return "INCONCLUSIVE", f"gate open, but {t_ms:+.0f} ms vs plain disk is outside the +/-{Q_TIE_MS:.0f} ms tie band"


def llama_verdict(t_ms, latched, write_gb, store_all_gb, ranks_split=False):
    if ranks_split:
        return "INCONCLUSIVE", ("the latch closed on SOME tensor-parallel ranks only: the unlatched rank kept writing every block of "
                                "chunks the engine serves only when all ranks hold them -- not the mechanism as designed (fixed in "
                                f"T102b: one latch per engine); this arm measured {t_ms:+.0f} ms vs cpu-only and {write_gb:.0f} GB written")
    if not latched:
        return "FAIL", "the gate never latched on Llama-2: the arm was store-all with the rule, not admission"
    if t_ms > L_FAIL_MS:
        return "FAIL", f"latched, but {t_ms:+.0f} ms over cpu-only: the warm-up cost more than admission recovered"
    share = write_gb / store_all_gb if store_all_gb else float("inf")
    parity = abs(t_ms) <= L_PARITY_MS
    writes = share <= WRITE_SHARE
    if parity and writes:
        return "PASS", f"latched, {t_ms:+.0f} ms vs cpu-only (parity bar {L_PARITY_MS:.0f}), writes {write_gb:.0f} GB = {share:.0%} of store-all"
    missed = []
    if not parity:
        missed.append(f"parity ({t_ms:+.0f} ms, bar {L_PARITY_MS:.0f})")
    if not writes:
        missed.append(f"writes ({write_gb:.0f} GB = {share:.0%} of store-all, bar {WRITE_SHARE:.0%}: the store-all warm-up before the latch is the cost)")
    return "INCONCLUSIVE", "latched; missed " + " and ".join(missed)


def overall(qv, lv):
    if qv == "PASS" and lv == "PASS":
        return "PASS -- one configuration is right on both models: open where reads win, latched where they lose."
    if "FAIL" in (qv, lv):
        return f"FAIL CONDITION MET (Qwen {qv}, Llama {lv}) -- the gate is not yet one configuration for both models."
    return f"INCONCLUSIVE (Qwen {qv}, Llama {lv}) -- report each half with the bar it missed."


def _rows(arm):
    d = json.load(open(f"results/prefetch_ceiling/{arm}.json"))
    return {r["index"]: r["ttft"] for r in d["results"] if not r.get("error") and r.get("ttft") is not None}


def _pair(a, b):
    A, B = _rows(a), _rows(b)
    c = sorted(set(A) & set(B)); d = [B[i] - A[i] for i in c]
    m = st.mean(d); se = st.stdev(d) / math.sqrt(len(c))
    return m * 1000, se * 1000, (m / se if se else 0.0), len(c)


def _dev(arm):
    try:
        d = json.load(open(f"logs/device_reads_{arm}.json"))
        return d["bytes_read"] / 1e9, d["bytes_written"] / 1e9
    except Exception:
        return None, None


def _log(arm):
    try:
        return open(f"logs/serve_lmcache_{arm}.log", errors="replace").read()
    except OSError:
        return ""


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("lmp"); ap.add_argument("--store-all-gb", type=float, default=2232.0)
    ap.add_argument("--llama-lmp", default=None,
                    help="T107: take the Llama pair from another session's prefix (the re-run with one latch per engine); "
                         "each pair is still same-session, the two halves are not -- and were never compared with each other")
    a = ap.parse_args(argv)
    llmp = a.llama_lmp or a.lmp
    LC, LG, QD, QG = f"{llmp}l_cpuonly", f"{llmp}l_gated", f"{a.lmp}q_disk", f"{a.lmp}q_gated"
    print("(T102) GATED STORE ADMISSION ON LMCACHE -- one env on both models (Crucial, LMCache 0.5.4, 1,000 requests per arm, same session per model).")
    if llmp != a.lmp:
        print(f"  LLAMA HALF FROM THE RE-RUN {llmp} (T107: one latch per engine); Qwen half from {a.lmp}. {a.lmp}l_gated latched on one rank only and is reported beside it, not pooled.")
    print(f"  second minus first; NEGATIVE = second faster. Registered: Qwen PASSES if |tQ| <= {Q_TIE_MS:.0f} ms and the gate stays OPEN;")
    print(f"  Llama PASSES if |tL| <= {L_PARITY_MS:.0f} ms, the gate LATCHES, and writes <= {WRITE_SHARE:.0%} of T76's store-all arm ({a.store_all_gb:.0f} GB, cross-session).")
    for arm, lab in ((LC, "llama cpu-only"), (LG, "llama GATED"), (QD, "qwen plain disk"), (QG, "qwen GATED")):
        rb, wb = _dev(arm)
        devs = "device n/a" if rb is None else f"device read {rb:6.1f} GB / wrote {wb:7.1f} GB"
        print(f"  {arm:<20}({lab:<15}) mean ttft {st.mean(_rows(arm).values()) * 1000:6.0f} ms  {devs}")
    tL, sL, zL, nL = _pair(LC, LG); tQ, sQ, zQ, nQ = _pair(QD, QG)
    print(f"  tL llama cpu-only -> GATED   {tL:+7.0f} +/- {sL:<4.0f} t={zL:+5.1f} n={nL}")
    print(f"  tQ qwen  disk     -> GATED   {tQ:+7.0f} +/- {sQ:<4.0f} t={zQ:+5.1f} n={nQ}")
    for arm in (LG, QG):
        c = counters(_log(arm))
        pre = f"{c['admit_gate_lose']} of {c['admit_gate_shadow']} priced hits lost before"
        if c["admit_gate_latched"]:
            post = c["admit_gate_shadow_after"]
            share = (100.0 * c['admit_gate_lose_after'] / post) if post else 0.0
            # 09-20: 183 of 183 lost AFTER the latch and this line called it "admission's own footprint". It was the opposite:
            # the rule's held rate is refreshed only by the reads it allows, so a rule that declines stops measuring.
            why = ("the rule STILL declines: its held rate is refreshed only by reads it allows (svc %d MB/s at the end)" % c["wait_svc_mbps"]
                   if share >= 50.0 else "admission's own footprint")
            print(f"  {arm}: LATCHED at priced hit {c['admit_gate_latched_at']} ({pre}); after it {c['admit_gate_lose_after']} of {post} lose "
                  f"({share:.0f}%) -- {why}; declined {c['admit_declined']:,} of {c['admit_offers']:,} offers, "
                  f"{c['admit_gate_passthrough']:,} stored while open")
        else:
            print(f"  {arm}: gate OPEN for the whole run ({pre}, {(100.0 * c['admit_gate_lose'] / c['admit_gate_shadow'] if c['admit_gate_shadow'] else 0):.0f}%); "
                  f"all {c['admit_offers']:,} offers stored, as LMCache ships")
    _, wL = _dev(LG)
    qv, qd = qwen_verdict(tQ, bool(counters(_log(QG))["admit_gate_latched"]))
    split = ranks_disagree(_log(LG))
    if split:
        print(f"  {LG}: RANKS DISAGREE on the latch: {rank_latches(_log(LG))}")
    lv, ld = llama_verdict(tL, bool(counters(_log(LG))["admit_gate_latched"]), wL or 0.0, a.store_all_gb, ranks_split=split)
    print(f"  QWEN  {qv}: {qd}")
    print(f"  LLAMA {lv}: {ld}")
    print(f"  VERDICT: {overall(qv, lv)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
