#!/usr/bin/env python3
"""T109 (2026-09-20): gated admission on Llama-2, third run -- with the BOUNDED PROBE, and with the SKIP-EXISTING PUT beside it.

    tools/t109_analysis.py lm_g3

T107 validated one-latch-per-engine and exposed two things: the fetch rule went blind after ONE slow sample (201 MB/s) and declined
215 of 216 hits for thirty minutes; and every declined hit was recomputed, re-offered and WRITTEN again (15,617 of 24,949 offers,
2,105 GB = 94% of store-all). This pair of treatment arms tests the two fixes, one added at a time, against the same-session control:

    lm_<sfx>l_cpuonly      LMCache cpu-only                                          -- the parity reference
    lm_<sfx>l_probe        T107's gated arm + RLKV_LMCACHE_WAIT_PROBE_STALE_S=60      -- does a rule that keeps measuring recover the write saving?
    lm_<sfx>l_probe_skip   the same + RLKV_LMCACHE_SKIP_EXISTING_PUT=1                -- and with re-offered chunks not written again?

REGISTERED BEFORE THE RUN (data/task_queue.json T109), T102's Llama bars UNCHANGED, per treatment arm, second minus first:
  PASSES if |t| <= 300 ms vs cpu-only AND the gate latched on every rank AND device writes <= 30% of T76's store-all arm (670 GB).
  FAILS if t > +500 ms, or the gate never latched, or the ranks disagree.  Anything between is INCONCLUSIVE with the bar named.
  STATED BEFORE THE RUN: the write bar may still be missed by the store-all opening alone (T107: 2,977 offers, ~380 GB, before the
  latch) plus admission's own level (T76: 621 GB per arm) -- about 1,000 GB = 45%. That would be INCONCLUSIVE-on-writes, reported as
  such; what this run is FOR is the comparison with T107's 2,105 GB, and the probe's effect on the rule (reported, no bar):
  wait_probe > 0, and the share of priced hits the rule still declines after the latch (T107: 185 of 185).
"""
import argparse
import statistics as st
import sys

import t102_analysis as t2


def after_latch(c):
    n = c["admit_gate_shadow_after"]
    return (c["admit_gate_lose_after"], n, (100.0 * c["admit_gate_lose_after"] / n) if n else 0.0)


def extra(text):
    import re
    out = {}
    for k in ("wait_probe", "put_skip_existing", "wait_defer", "wait_fetch", "reads"):
        v = [int(x) for x in re.findall(r"\b%s=(\d+)" % k, text)]
        out[k] = max(v) if v else 0
    return out


def main(argv=None):
    ap = argparse.ArgumentParser(); ap.add_argument("lmp"); ap.add_argument("--store-all-gb", type=float, default=2232.0)
    ap.add_argument("--t107-gb", type=float, default=2105.0)
    a = ap.parse_args(argv)
    LC = f"{a.lmp}l_cpuonly"; ARMS = ((f"{a.lmp}l_probe", "gated + probe"), (f"{a.lmp}l_probe_skip", "gated + probe + skip-existing"))
    print("(T109) GATED ADMISSION ON LLAMA-2, THIRD RUN: the bounded probe, then the skip-existing put (Crucial, LMCache 0.5.4, 1,000 requests per arm, one session).")
    print(f"  second minus first; NEGATIVE = second faster. Registered per arm: PASS if |t| <= {t2.L_PARITY_MS:.0f} ms, latched on EVERY rank, writes <= {t2.WRITE_SHARE:.0%} of {a.store_all_gb:.0f} GB;")
    print(f"  FAIL if t > +{t2.L_FAIL_MS:.0f} ms, never latched, or the ranks disagree. Stated before the run: ~1,000 GB (45%) is the floor the opening + admission imply; T107 wrote {a.t107_gb:.0f} GB.")
    rb, wb = t2._dev(LC)
    print(f"  {LC:<22}(cpu-only                     ) mean ttft {st.mean(t2._rows(LC).values()) * 1000:6.0f} ms")
    verdicts = []
    for arm, lab in ARMS:
        rb, wb = t2._dev(arm); text = t2._log(arm); c = t2.counters(text); e = extra(text)
        t, se, z, n = t2._pair(LC, arm)
        print(f"  {arm:<22}({lab:<29}) mean ttft {st.mean(t2._rows(arm).values()) * 1000:6.0f} ms  device read {rb or 0:6.1f} GB / wrote {wb or 0:7.1f} GB")
        print(f"      cpu-only -> this arm  {t:+7.0f} +/- {se:<4.0f} t={z:+5.1f} n={n}   writes = {100.0 * (wb or 0) / a.store_all_gb:.0f}% of store-all, {100.0 * (wb or 0) / a.t107_gb:.0f}% of T107")
        la, na, sa = after_latch(c)
        print(f"      latched at priced hit {c['admit_gate_latched_at']}; ranks {t2.rank_latches(text)}; probes fired {e['wait_probe']}; after the latch the rule "
              f"declined {la} of {na} priced hits ({sa:.0f}%; T107: 185 of 185); reads {e['reads']:,}; stored {c['admit_stored']:,} of {c['admit_offers']:,} offers; "
              f"re-offers not re-written {e['put_skip_existing']:,}")
        v, d = t2.llama_verdict(t, bool(c["admit_gate_latched"]), wb or 0.0, a.store_all_gb, ranks_split=t2.ranks_disagree(text))
        verdicts.append(v); print(f"      {v}: {d}")
    print(f"  VERDICT: probe {verdicts[0]}, probe + skip-existing {verdicts[1]} (each against T102's registered Llama bars; the Qwen half is T102's PASS)")
    return 0


if __name__ == "__main__":
    sys.path.insert(0, __import__("os").path.dirname(__import__("os").path.abspath(__file__)))
    sys.exit(main())
