#!/usr/bin/env python3
"""T110 (2026-09-21): THE CORRECTED RULE AGAINST THE FIXED THRESHOLD, ON BOTH MODELS -- the wait measured from finished loads.

    tools/t110_analysis.py lm_f1 [--mode A|B]

T108 showed the fixed threshold (LMCache's min_retrieve_tokens=4096) beating our rule on Llama-2 by 2,248 +/- 122 ms, because the
rule priced bytes in flight and called 2.0 s loads wins. T110's rule prices the wait that FINISHED loads suffered
(RLKV_LMCACHE_WAIT_FINISHED=1) and keeps T109's bounded probe.

REGISTERED BEFORE THE RUN (data/task_queue.json T110), second minus first, NEGATIVE = second faster:
  MODE A  lKF = llama K=4096 -> corrected rule     qDF = qwen disk as shipped -> corrected rule
    PASSES if lKF <= +300 ms (a tie with, or a win over, the fixed threshold that beat the rule in T108) AND |qDF| <= 100 ms (silent
    where reads win -- where the same K cost +1,625 ms): ONE rule right on both models.
    FAILS if lKF > +300 ms at t >= +3 (the fixed threshold still beats the corrected rule on Llama-2), or qDF > +100 ms at t >= +3
    (the correction costs where reads win). Anything else is INCONCLUSIVE, with the half named.
    VALIDITY: the corrected arm must have sampled finished loads on each model (wait_fin_samples > 0), and on Llama-2 it must have
    priced hits with them (wait_fin_priced > 0); otherwise it is T108's rule under a new name (INVALID).
    STATED, NOT A BAR: the expectation is that on Llama-2 the corrected rule declines most hits (T108: the measured wait implies a
    threshold of 24,800-42,200 tokens against an 8,192 context) and that the probe fires about once a minute.
  MODE B  lKN = llama K=4096 -> never-load (K=8192 = the context). REPORTED, no bar: what the best static choice is worth on Llama-2.
"""
import argparse
import re
import statistics as st
import sys

import t108_analysis as t8

TIE_L, TIE_Q, T_BAR = 300.0, 100.0, 3.0


def counter(text, name):
    """The largest value of one hook counter over every stats line (the ranks' lines interleave; the maximum is the busiest rank)."""
    v = [int(x) for x in re.findall(r"\b%s=(\d+)" % re.escape(name), text)]
    return max(v) if v else 0


def valid(l_text, q_text):
    bad = []
    if counter(l_text, "wait_fin_samples") <= 0:
        bad.append("Llama-2: no finished load was ever sampled")
    elif counter(l_text, "wait_fin_priced") <= 0:
        bad.append("Llama-2: finished loads were sampled but no hit was ever priced with their wait")
    if counter(q_text, "wait_fin_samples") <= 0:
        bad.append("Qwen: no finished load was ever sampled")
    return (not bad), "; ".join(bad)


def verdict_a(lkf, lkf_t, qdf, qdf_t, is_valid=True, why=""):
    if not is_valid:
        return "INVALID", f"the corrected arm is T108's rule under a new name: {why}"
    l_fail = lkf > TIE_L and lkf_t >= T_BAR
    q_fail = qdf > TIE_Q and qdf_t >= T_BAR
    if l_fail or q_fail:
        parts = []
        if l_fail:
            parts.append(f"the fixed threshold still beats the corrected rule on Llama-2: {lkf:+.0f} ms (t {lkf_t:+.1f})")
        if q_fail:
            parts.append(f"the correction costs where reads win: {qdf:+.0f} ms on Qwen (t {qdf_t:+.1f})")
        return "FAIL", "; ".join(parts)
    l_ok, q_ok = lkf <= TIE_L, abs(qdf) <= TIE_Q
    if l_ok and q_ok:
        how = "BEATS" if (lkf <= -TIE_L and lkf_t <= -T_BAR) else "ties"
        return "PASS", (f"ONE rule, right on both models: on Llama-2 it {how} the fixed threshold that beat it in T108 ({lkf:+.0f} ms, t {lkf_t:+.1f}); "
                        f"on Qwen it is silent ({qdf:+.0f} ms, t {qdf_t:+.1f}) where the same K cost +1,625")
    missed = []
    if not l_ok:
        missed.append(f"Llama-2: {lkf:+.0f} ms (t {lkf_t:+.1f}) is over the +{TIE_L:.0f} band but not significant")
    if not q_ok:
        missed.append(f"Qwen: {qdf:+.0f} ms (t {qdf_t:+.1f}) is outside +/-{TIE_Q:.0f}")
    return "INCONCLUSIVE", "; ".join(missed)


def rule_line(arm, text):
    pr, df = counter(text, "wait_decisions"), counter(text, "wait_defer")
    return (f"  {arm}: priced {pr:,} hits, declined {df:,} ({(100.0 * df / pr if pr else 0):.0f}%), probes {counter(text, 'wait_probe')}, "
            f"finished loads sampled {counter(text, 'wait_fin_samples'):,}, hits priced with their wait {counter(text, 'wait_fin_priced'):,}, "
            f"highest wait EMA {counter(text, 'wait_fin_wait_ms'):,} ms (maxima over ranks)")


def main(argv=None):
    ap = argparse.ArgumentParser(); ap.add_argument("lmp"); ap.add_argument("--mode", choices=("A", "B"), default="A")
    a = ap.parse_args(argv)
    P = a.lmp
    print("(T110) THE CORRECTED RULE AGAINST THE FIXED THRESHOLD (Crucial, LMCache 0.5.4, 1,000 requests per arm, one session per model). "
          f"Mode {a.mode}.")
    print("  second minus first; NEGATIVE = second faster.")
    if a.mode == "A":
        print(f"  Registered: PASSES if llama K -> ours <= +{TIE_L:.0f} ms AND |qwen disk -> ours| <= {TIE_Q:.0f} ms; FAILS if llama K -> ours > +{TIE_L:.0f} at t >= +{T_BAR:.0f} "
              f"or qwen disk -> ours > +{TIE_Q:.0f} at t >= +{T_BAR:.0f}; INVALID if the corrected arm never sampled (Llama: never priced with) a finished load.")
        arms = ((f"{P}l_minret", "llama K=4096"), (f"{P}l_fin", "llama corrected rule"), (f"{P}q_disk", "qwen disk, as shipped"), (f"{P}q_fin", "qwen corrected rule"))
    else:
        print("  Registered: REPORTED, no pass bar -- llama K=4096 -> never-load (K=8192), the value of the best static choice on Llama-2.")
        arms = ((f"{P}l_minret", "llama K=4096"), (f"{P}l_never", "llama never-load"))
    for arm, lab in arms:
        rb, wb = t8._dev(arm)
        devs = "device n/a" if rb is None else f"device read {rb:6.1f} GB / wrote {wb:7.1f} GB"
        print(f"  {arm:<18}({lab:<22}) mean ttft {st.mean(t8._rows(arm).values()) * 1000:6.0f} ms  {devs}")
    if a.mode == "B":
        m, se, t, n = t8._pair(f"{P}l_minret", f"{P}l_never")
        print(f"  lKN llama K=4096 -> never-load  {m:+7.0f} +/- {se:<4.0f} t={t:+5.1f} n={n}")
        lo, sk = t8.threshold_counts(t8._log(f"{P}l_never"))
        print(f"  {P}l_never: skipped {sk:,} hits, loaded {lo:,} (a never-load arm loads none)")
        print("  REPORTED: " + ("never-load is the better static choice on Llama-2" if m < 0 else "K=4096 is the better static choice on Llama-2") + f" by {abs(m):.0f} ms")
        return 0
    lkf = t8._pair(f"{P}l_minret", f"{P}l_fin"); qdf = t8._pair(f"{P}q_disk", f"{P}q_fin")
    print(f"  lKF llama K=4096 -> ours  {lkf[0]:+7.0f} +/- {lkf[1]:<4.0f} t={lkf[2]:+5.1f} n={lkf[3]}")
    print(f"  qDF qwen  disk   -> ours  {qdf[0]:+7.0f} +/- {qdf[1]:<4.0f} t={qdf[2]:+5.1f} n={qdf[3]}")
    lt, qt = t8._log(f"{P}l_fin"), t8._log(f"{P}q_fin")
    print(rule_line(f"{P}l_fin", lt)); print(rule_line(f"{P}q_fin", qt))
    lo, sk = t8.threshold_counts(t8._log(f"{P}l_minret"))
    print(f"  {P}l_minret: skipped {sk:,} of {lo + sk:,} hits ({t8._pct(sk / (lo + sk) if lo + sk else None)})")
    ok, why = valid(lt, qt)
    v, msg = verdict_a(lkf[0], lkf[2], qdf[0], qdf[2], ok, why)
    print(f"  VERDICT {v}: {msg}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
