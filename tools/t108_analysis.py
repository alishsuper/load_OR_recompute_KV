#!/usr/bin/env python3
"""T108 (2026-09-20): THE TOKEN-SIZE RULE, RUN LIVE -- LMCache's own `min_retrieve_tokens` beside LMCache as shipped and our
measured rule, on both models, with ONE threshold.

    tools/t108_analysis.py lm_k1 [--k 4096]

The professors' proposal of 09-14 (decide fetch-or-recompute by token size) is a shipped LMCache setting: below K hit tokens the
retrieve is skipped and the engine recomputes. On this workload a hit is one document (3,328 tokens) or two (6,656), so K = 4,096
is the only threshold that is a policy of its own: recompute one-document hits, load two-document hits. Below 3,328 it is
always-fetch (LMCache as shipped), above 6,656 it is never-fetch.

REGISTERED BEFORE THE RUN (data/task_queue.json T108), second minus first, NEGATIVE = second faster:
  CLAIM A -- no single token threshold is right on both models.
      lK = llama disk -> K      expected NEGATIVE: under store-all most Llama loads lose, and K declines ~80% of them
      qK = qwen  disk -> K      expected POSITIVE: on Qwen every load wins, and the same K declines ~80% of them
    PASSES if lK <= -500 ms (t <= -3) AND qK >= +300 ms (t >= +3).  FAILS if |qK| <= 100 ms: the same K is harmless where reads
    win, so one static threshold serves both models on this workload.  Anything else is INCONCLUSIVE, with the half named.
  CLAIM B -- REPORTED, NOT A PASS BAR: lKW = llama K -> our measured rule. Stated expectation: within +/-300 ms. Under saturation
    ANY rule that declines most hits recovers most of the tier's cost (T82: MTDS's form at the measured rate tied ours). If
    lKW <= -300 at t <= -3 ours beats the threshold on Llama as well; if lKW >= +300 at t >= +3 the static threshold BEATS ours in
    this regime, and that is reported as it is.
  VALIDITY: on each model the K arm must skip between 5% and 95% of its hits; outside that band the threshold did not split
    this workload and the arm is another arm under a new name (INVALID).
  NOT TESTED HERE, stated: a threshold calibrated PER model (py-kvcache's design) reduces to never-fetch on Llama and
    always-fetch on Qwen -- both banked. What it cannot do is follow a change of the device's state inside one deployment.
    Our rule on Qwen is banked three times as silent and free (T53 -23 +/- 13, T96 +19 +/- 11, T102 +14 +/- 11) and is not re-run.
"""
import argparse
import json
import math
import re
import statistics as st
import sys

LK_BAR, QK_BAR, QK_TIE, KW_BAND, T_BAR = -500.0, 300.0, 100.0, 300.0, 3.0
LOAD_RE = re.compile(r"LMCache hit tokens: (\d+), need to load: (\d+)")
SKIP_RE = re.compile(r"LMCache hit tokens: (\d+), but need to load: (\d+) < min_retrieve (\d+)")


def threshold_counts(text):
    """(loaded, skipped) REQUESTS in a serve log. LMCache prints one of two lines per request that has a hit: the ordinary one
    ('need to load: N', N > 0 means a retrieve follows) or the min_retrieve one ('but need to load: N < min_retrieve K, skip')."""
    skipped = len(SKIP_RE.findall(text))
    loaded = sum(1 for _h, n in LOAD_RE.findall(text) if int(n) > 0)
    return loaded, skipped


def skip_share(text):
    loaded, skipped = threshold_counts(text)
    return (skipped / (loaded + skipped)) if (loaded + skipped) else None


def configured_k(text):
    m = re.findall(r"'min_retrieve_tokens': (\d+)", text)
    return max(int(x) for x in m) if m else None


def valid_split(share):
    return share is not None and 0.05 <= share <= 0.95


def claim_a(lk, lk_t, qk, qk_t, l_share, q_share):
    if not (valid_split(l_share) and valid_split(q_share)):
        return "INVALID", (f"the threshold did not split the hits (skipped {_pct(l_share)} on Llama, {_pct(q_share)} on Qwen; "
                           "registered band 5-95%): the K arm is always-fetch or never-fetch under another name")
    if abs(qk) <= QK_TIE:
        return "FAIL", (f"the same K costs only {qk:+.0f} ms on Qwen: one static threshold is harmless where reads win, so it serves "
                        "both models on this workload")
    helps = lk <= LK_BAR and lk_t <= -T_BAR
    hurts = qk >= QK_BAR and qk_t >= T_BAR
    if helps and hurts:
        return "PASS", (f"ONE threshold, two signs: K helps on Llama ({lk:+.0f} ms, t {lk_t:+.1f}) where loads lose and hurts on Qwen "
                        f"({qk:+.0f} ms, t {qk_t:+.1f}) where every load wins -- a token count cannot be right on both")
    missed = []
    if not helps:
        missed.append(f"Llama: K moved the tier by {lk:+.0f} ms (t {lk_t:+.1f}), bar <= {LK_BAR:.0f} at t <= -{T_BAR:.0f}")
    if not hurts:
        missed.append(f"Qwen: K cost {qk:+.0f} ms (t {qk_t:+.1f}), bar >= +{QK_BAR:.0f} at t >= +{T_BAR:.0f}")
    return "INCONCLUSIVE", "; ".join(missed)


def claim_b(kw, kw_t):
    if kw <= -KW_BAND and kw_t <= -T_BAR:
        return f"our measured rule BEATS the threshold on Llama as well: {kw:+.0f} ms (t {kw_t:+.1f})"
    if kw >= KW_BAND and kw_t >= T_BAR:
        return f"the static threshold BEATS our rule on Llama in this regime: {kw:+.0f} ms (t {kw_t:+.1f}) -- reported as it is"
    return (f"within the stated band: {kw:+.0f} ms (t {kw_t:+.1f}), band +/-{KW_BAND:.0f} -- under saturation any rule that declines "
            "most hits recovers most of the tier's cost; the threshold's failure is Claim A, not this pair")


def _pct(x):
    return "n/a" if x is None else f"{100.0 * x:.0f}%"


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
    ap = argparse.ArgumentParser(); ap.add_argument("lmp"); ap.add_argument("--k", type=int, default=4096)
    a = ap.parse_args(argv)
    P = a.lmp
    LC, LD, LK, LW, QD, QK = f"{P}l_cpuonly", f"{P}l_disk", f"{P}l_minret", f"{P}l_wait", f"{P}q_disk", f"{P}q_minret"
    print(f"(T108) THE TOKEN-SIZE RULE, RUN LIVE: LMCache's own min_retrieve_tokens={a.k} on both models (Crucial, LMCache 0.5.4, 1,000 requests per arm, one session per model).")
    print(f"  second minus first; NEGATIVE = second faster. Registered: CLAIM A passes if llama disk->K <= {LK_BAR:.0f} ms (t <= -{T_BAR:.0f}) AND qwen disk->K >= +{QK_BAR:.0f} ms (t >= +{T_BAR:.0f});")
    print(f"  fails if |qwen disk->K| <= {QK_TIE:.0f} ms. CLAIM B (llama K -> our rule) is REPORTED with a stated band of +/-{KW_BAND:.0f} ms, not a pass bar. K arm valid if it skips 5-95% of hits.")
    for arm, lab in ((LC, "llama cpu-only"), (LD, "llama disk, as shipped"), (LK, f"llama K={a.k}"), (LW, "llama our rule"), (QD, "qwen disk, as shipped"), (QK, f"qwen K={a.k}")):
        rb, wb = _dev(arm)
        devs = "device n/a" if rb is None else f"device read {rb:6.1f} GB / wrote {wb:7.1f} GB"
        print(f"  {arm:<18}({lab:<22}) mean ttft {st.mean(_rows(arm).values()) * 1000:6.0f} ms  {devs}")
    out = {}
    for name, x, y, lab in (("lD", LC, LD, "llama cpu-only -> disk   "), ("lK", LD, LK, "llama disk     -> K      "), ("lW", LD, LW, "llama disk     -> ours   "),
                            ("lKW", LK, LW, "llama K        -> ours   "), ("qK", QD, QK, "qwen  disk     -> K      ")):
        out[name] = _pair(x, y)
        m, se, t, n = out[name]
        print(f"  {name:<3} {lab} {m:+7.0f} +/- {se:<4.0f} t={t:+5.1f} n={n}")
    shares = {}
    for arm in (LK, QK):
        text = _log(arm); loaded, skipped = threshold_counts(text); shares[arm] = skip_share(text)
        print(f"  {arm}: configured K={configured_k(text)}; skipped {skipped:,} of {loaded + skipped:,} hits ({_pct(shares[arm])}), loaded {loaded:,}")
    wt = _log(LW); dec = [int(x) for x in re.findall(r"\bwait_decisions=(\d+)", wt)]; dfr = [int(x) for x in re.findall(r"\bwait_defer=(\d+)", wt)]
    if dec:
        print(f"  {LW}: our rule priced {max(dec):,} hits and declined {max(dfr):,} ({100.0 * max(dfr) / max(max(dec), 1):.0f}%) (maxima over ranks)")
    va, da = claim_a(out["lK"][0], out["lK"][2], out["qK"][0], out["qK"][2], shares[LK], shares[QK])
    print(f"  CLAIM A {va}: {da}")
    print(f"  CLAIM B (reported): {claim_b(out['lKW'][0], out['lKW'][2])}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
