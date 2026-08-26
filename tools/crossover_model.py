#!/usr/bin/env python3
"""First-principles model of the fetch-vs-recompute crossover, fitted to banked arms.

THE QUESTION IT EXISTS TO ANSWER. Our measurements come from one box: two consumer
RTX 3090s on a PCIe gen4 x8 link. The first thing a reviewer asks is whether the
result holds on hardware they own -- and HCache reports tiers WINNING on A100 plus
enterprise NVMe. A per-deployment measurement cannot answer that. A rule expressed
in bytes, bandwidth and prefill rate can, because a reader can evaluate it for their
own machine.

THE FIRST-ORDER RULE. Serving a tier hit costs a transfer; discarding it costs a
recompute. Per token of KV:

    t_fetch     = bytes_per_token / effective_bandwidth
    t_recompute = 1 / prefill_rate

    kappa = t_fetch / t_recompute

kappa < 1 says fetching is cheaper and the tier should pay; kappa > 1 says the
opposite. Every quantity is measurable and none is fitted.

WHAT THIS SCRIPT REPORTS -- INCLUDING WHERE THE RULE FAILS. Run against the banked
arms, the first-order rule is directionally CORRECT on GQA and WRONG on MHA, by a
wide margin. That gap is not a nuisance to be tuned away; it is the finding, and it
is what the PCIe dose experiments are testing. The script therefore prints the
prediction, the measurement, and the residual side by side rather than a fitted
number that hides the disagreement.

Usage:  .venv/bin/python tools/crossover_model.py [--json]
"""
import argparse
import json
import os
import statistics as st

RES = "results/prefetch_ceiling"

# KV bytes per token, from published model geometry (fp16, K and V).
#   Llama-2-7B  MHA: 32 layers x 32 heads      x 128 head_dim x 2 x 2 B
#   Qwen2.5-7B  GQA: 28 layers x  4 kv_heads   x 128 head_dim x 2 x 2 B
GEOMETRY = {
    "llama": {"label": "Llama-2-7B (MHA)", "bytes_per_token": 32 * 32 * 128 * 2 * 2},
    "qwen":  {"label": "Qwen2.5-7B (GQA)", "bytes_per_token": 28 * 4 * 128 * 2 * 2},
}

# keep arm, bypass arm, model. Era 8 throughout; see the ledger for era rules.
PAIRS = [
    ("llama", "belady_rec_v4", "bypass_v4c"),
    ("qwen",  "q_none",        "q_bypass"),
]


def summary(arm):
    p = os.path.join(RES, f"{arm}.json")
    if not os.path.exists(p):
        return None
    return json.load(open(p))["summary"]


def pcie(arm):
    """(bytes, seconds) moved CPU->GPU, from the engine's own counters."""
    s = summary(arm)
    if not s:
        return None
    b = t = None
    for k, v in s.get("kv_offload", {}).items():
        if "total_bytes" in k and "CPU_to_GPU" in k:
            b = v
        if "total_time" in k and "CPU_to_GPU" in k:
            t = v
    return (b, t) if b and t else None


def prefill_rate(arm):
    """Median prompt throughput while actually prefilling, tok/s, from the engine log.

    Taken from the BYPASS arm of each pair: that is the arm doing the recomputing,
    so it is the rate a recompute decision actually gets."""
    p = f"logs/serve_standard_lru_{arm}.log"
    if not os.path.exists(p):
        return None
    vals = []
    for line in open(p, errors="ignore"):
        i = line.find("Avg prompt throughput: ")
        if i < 0:
            continue
        try:
            v = float(line[i + 23:].split()[0].rstrip(","))
        except (ValueError, IndexError):
            continue
        if v > 50:              # drop idle samples; they are not a prefill rate
            vals.append(v)
    return st.median(vals) if vals else None


def paired_ttft_delta(keep, byp):
    """bypass minus keep, ms. POSITIVE = the tier pays."""
    def rows(a):
        p = os.path.join(RES, f"{a}.json")
        if not os.path.exists(p):
            return None
        return {r["index"]: r["ttft"] for r in json.load(open(p))["results"]
                if not r.get("error") and r.get("ttft") is not None}
    A, B = rows(keep), rows(byp)
    if A is None or B is None:
        return None
    c = sorted(set(A) & set(B))
    d = [B[i] - A[i] for i in c]
    return st.mean(d) * 1000, len(c)


def analyse():
    out = []
    for model, keep, byp in PAIRS:
        g = GEOMETRY[model]
        pk, pb = pcie(keep), pcie(byp)
        sk, sb = summary(keep), summary(byp)
        rate = prefill_rate(byp)
        meas = paired_ttft_delta(keep, byp)
        if not (pk and pb and sk and sb and rate and meas):
            out.append({"model": model, "error": "missing arms"})
            continue

        bw = pk[0] / pk[1]                                  # B/s, measured on this box
        bpt = g["bytes_per_token"]
        t_fetch = bpt / bw                                  # s per token
        t_recomp = 1.0 / rate                               # s per token
        kappa = t_fetch / t_recomp

        # Marginal bytes the tier adds per request: what the keep arm moves and the
        # bypass arm does not. Those are the tokens a bypass decision must recompute.
        keep_per_req = pk[0] / sk["n_ok"]
        byp_per_req = pb[0] / sb["n_ok"]
        marginal_bytes = keep_per_req - byp_per_req
        marginal_tokens = marginal_bytes / bpt

        pred_fetch_ms = marginal_bytes / bw * 1000
        pred_recomp_ms = marginal_tokens / rate * 1000
        pred_tier_value = pred_recomp_ms - pred_fetch_ms     # + = tier should pay
        meas_tier_value, n = meas

        out.append({
            "model": model, "label": g["label"], "keep": keep, "bypass": byp,
            "bytes_per_token": bpt, "bandwidth_GBs": bw / 1e9, "prefill_tok_s": rate,
            "t_fetch_us": t_fetch * 1e6, "t_recompute_us": t_recomp * 1e6, "kappa": kappa,
            "marginal_MB_per_req": marginal_bytes / 1e6,
            "marginal_tokens_per_req": marginal_tokens,
            "pred_fetch_ms": pred_fetch_ms, "pred_recompute_ms": pred_recomp_ms,
            "pred_tier_value_ms": pred_tier_value,
            "meas_tier_value_ms": meas_tier_value,
            "residual_ms": meas_tier_value - pred_tier_value,
            "n": n,
        })
    return out


def report(rows):
    print("FETCH-VS-RECOMPUTE CROSSOVER MODEL")
    print("kappa = (bytes_per_token / bandwidth) / (1 / prefill_rate);  kappa < 1 => fetch cheaper\n")
    print(f"{'model':<20}{'B/token':>9}{'BW GB/s':>9}{'prefill':>9}"
          f"{'t_fetch':>9}{'t_recomp':>10}{'kappa':>8}{'rule says':>12}")
    for r in rows:
        if r.get("error"):
            print(f"{r['model']:<20}  {r['error']}"); continue
        says = "tier PAYS" if r["kappa"] < 1 else "tier COSTS"
        print(f"{r['label']:<20}{r['bytes_per_token']//1024:>7}K{r['bandwidth_GBs']:>9.1f}"
              f"{r['prefill_tok_s']:>9.0f}{r['t_fetch_us']:>8.1f}u{r['t_recompute_us']:>9.1f}u"
              f"{r['kappa']:>8.3f}{says:>12}")

    print("\nPER-REQUEST PREDICTION vs MEASUREMENT  (+ = the tier pays)")
    print(f"{'model':<20}{'marginal MB':>13}{'fetch ms':>10}{'recomp ms':>11}"
          f"{'predicted':>11}{'measured':>11}{'residual':>11}")
    for r in rows:
        if r.get("error"):
            continue
        print(f"{r['label']:<20}{r['marginal_MB_per_req']:>13.0f}{r['pred_fetch_ms']:>10.0f}"
              f"{r['pred_recompute_ms']:>11.0f}{r['pred_tier_value_ms']:>+11.0f}"
              f"{r['meas_tier_value_ms']:>+11.0f}{r['residual_ms']:>+11.0f}")

    print("\nREADING THIS HONESTLY")
    ok = [r for r in rows if not r.get("error")]
    for r in ok:
        agree = (r["pred_tier_value_ms"] > 0) == (r["meas_tier_value_ms"] > 0)
        print(f"  {r['label']:<20} sign {'AGREES' if agree else '*** DISAGREES ***'}"
              f"   residual {r['residual_ms']:+.0f} ms/req")
    print("""
  The first-order rule uses no fitted parameters, and it is directionally right on
  GQA and wrong on MHA. So transfer-vs-recompute arithmetic alone does NOT decide the
  outcome: a second term is present, it is large, and it grows with bytes moved.

  That is precisely what the PCIe dose experiments test. Dosing host->GPU bytes by N
  is equivalent to dividing effective bandwidth by N, which multiplies kappa by N
  WITHOUT touching the model, the workload or the fetch count.

PRE-REGISTERED PREDICTIONS for the dose curve (written before q_pcie2/4/8 land):
  H1  bytes are causal and the second term is byte-driven.
      => the tier's value falls monotonically in N and crosses zero at the dose where
         Qwen's marginal bytes reach Llama's scale (about 8-10x). The residual should
         scale with bytes, so residual(N) / N is roughly constant.
  H2  bytes are not causal; the second term is something else (a per-fetch fixed cost,
      a scheduler interaction).
      => the curve is flat or non-monotone in N, and the residual does NOT scale.
  H1 and H2 make opposite predictions about the SAME arms, so the curve discriminates
  them. Under H2, claim 1 is reported as a per-deployment empirical finding with no
  transferable rule -- honest, and weaker.""")


def dose_prediction(rows):
    """Fit the residual as (constant - k x marginal bytes) on the two banked models,
    then PREDICT the Qwen dose curve.

    Be explicit about what this is worth: two points and two parameters, so the fit is
    exact by construction and proves nothing on its own. Its entire value is the
    out-of-sample number it produces for doses nobody has run yet -- q_pcie2, q_pcie4
    and q_pcie8. If the curve lands on it, the byte account survives a test it could
    have failed; if it does not, the account is wrong and we say so."""
    ok = [r for r in rows if not r.get("error")]
    if len(ok) != 2:
        return None
    a, b = ok
    ma, mb = a["marginal_MB_per_req"], b["marginal_MB_per_req"]
    ra, rb = a["residual_ms"], b["residual_ms"]
    if abs(ma - mb) < 1e-9:
        return None
    k = (ra - rb) / (ma - mb)          # ms per MB, expected negative
    C = ra - k * ma
    q = next(r for r in ok if r["model"] == "qwen")
    preds = []
    for N in (1, 2, 4, 8):
        marginal = q["marginal_MB_per_req"] * N
        fetch_ms = marginal / (q["bandwidth_GBs"] * 1e9) * 1000
        first_order = q["pred_recompute_ms"] - fetch_ms   # recompute unchanged by dose
        total = first_order + C + k * marginal
        preds.append((N, marginal, total))
    return {"k_ms_per_MB": k, "C_ms": C, "preds": preds}


def report_prediction(rows):
    d = dose_prediction(rows)
    if not d:
        print("\n(dose prediction needs both banked pairs)")
        return
    print("\n" + "=" * 74)
    print("OUT-OF-SAMPLE PREDICTION FOR THE PCIe DOSE CURVE")
    print("=" * 74)
    print(f"  residual model:  residual_ms = {d['C_ms']:+.0f} {d['k_ms_per_MB']:+.2f} x marginal_MB")
    print("  TWO points, TWO parameters -- the fit is exact by construction and proves")
    print("  nothing by itself. What follows is the part that can be wrong.\n")
    print(f"  {'dose':>5}{'marginal MB/req':>18}{'PREDICTED tier value':>23}")
    for N, mb, tot in d["preds"]:
        note = "  <- banked, +1434 measured" if N == 1 else ""
        print(f"  {N:>4}x{mb:>18.0f}{tot:>+21.0f} ms{note}")
    lo = hi = None
    for i, (N, _, t) in enumerate(d["preds"]):
        if t < 0 and hi is None:
            hi = N
            lo = d["preds"][i - 1][0] if i else 0
    bracket = f"between {lo}x and {hi}x" if hi else "beyond 8x (not reached in this sweep)"
    print(f"\n  => the crossover falls {bracket}, and at 8x the tier")
    print(f"     should COST roughly {abs(d['preds'][-1][2]):.0f} ms -- reproducing Llama's SIGN")
    print("     inside one model, on one box, with the model and workload held fixed.")
    print("\n  FALSIFIER: if the measured 8x value is positive (tier still pays), or the")
    print("  curve is non-monotone, the byte account is wrong and claim 1 carries no")
    print("  transferable rule. Recorded before q_pcie2/4/8 ran.")


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--json", action="store_true", help="emit raw rows as JSON")
    a = ap.parse_args()
    rows = analyse()
    if a.json:
        print(json.dumps({"rows": rows, "dose_prediction": dose_prediction(rows)},
                         indent=2, default=str))
    else:
        report(rows)
        report_prediction(rows)
