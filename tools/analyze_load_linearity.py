"""
analyze_load_linearity.py -- is KV load time linear in bytes, or does it knee?

WHY THIS EXISTS. Four mechanism candidates have been eliminated, each on its own
leg (disk I/O 0.8%, recompute throughput 4%, queueing amplification 5x of a 42.8x
effect, critical-path PCIe bytes 8%). None explains why ~99 ms/request of verified
transfer costs Llama 4,238 ms of TTFT (42.8x) while 70 ms/request costs Qwen 151 ms
(2.2x). MTDS (Springer, Complex & Intell. Syst. 2025, DOI 10.1007/s40747-025-02200-4)
reports empirically that "KV cache loading time exhibits a non-linear slow-then-fast
growth trend, while the KV cache recomputation time grows linearly."

If load time has a knee, Llama's transfers could sit past it and Qwen's before it --
producing a large asymmetry from a small byte ratio, which is exactly the shape the
four dose tests failed to explain. No dose test could have caught it: a dose scales
magnitude, not position on a curve.

WHAT THIS MEASURES, AND WHAT IT CANNOT. vLLM's offloading counters give, per arm,
aggregate load bytes, aggregate load time, a transfer-count, and an 11-bucket size
histogram -- but NOT per-transfer (size, time) pairs. So this tool cannot fit a curve
within one arm. What it can do is compare ms-per-MB ACROSS arms whose mean transfer
size differs. Under linearity ms/MB is invariant to the size distribution; under a
slow-then-fast knee, arms with larger mean transfers must show HIGHER ms/MB.

This is the load-EXECUTION leg only. The counter times the transfer, not the
requesting sequence's wait for it. A null here eliminates the non-linearity candidate
for execution and says nothing about queueing -- the same "each on its own leg"
discipline the other four eliminations follow. Do not over-read it.

PRE-REGISTRATION, and an honest disclosure about it.
  DISCLOSED: two arms (none_v4, q_none) were inspected before this threshold was
  written -- they showed ms/MB of 0.0864 and 0.0869. The threshold below is therefore
  NOT blind for those two. It IS pre-registered for every other arm this scans, and
  for the within-model trend, which is the part that carries the verdict.

  * SUPPORTS the knee: ms/MB rises with mean transfer size -- specifically, the
    high-mean-size group exceeds the low-mean-size group by >= 1.5x. To account for a
    42.8x vs 2.2x amplification asymmetry, a mechanism must be large; a knee worth
    less than 1.5x in ms/MB cannot carry it.
  * FALSIFIER: ms/MB agrees within +/-20% across a mean-transfer-size range of >= 2x.
    That is linearity at the observed scale, and the candidate is ELIMINATED on the
    execution leg. Report it as a fifth elimination, with the leg named.
  * INCONCLUSIVE: fewer than 2 arms per model with gate-clean counters, or a mean-size
    range below 2x. Say so; do not report a verdict.

Usage:
    analyze_load_linearity.py results/prefetch_ceiling/*.json
    analyze_load_linearity.py --json results/**/*.json      # machine-readable
"""
from __future__ import annotations

import argparse
import json
import math
import os
import re
import sys

# The dose arms inflate real transfer volume while the byte counters, by design,
# tally only real descriptors (see scripts/pcie_dose.py). Their bytes/time ratio is
# therefore meaningless here and including them would manufacture a fake knee.
DOSE_ARMS = ("pcie8", "_dose", "byte_dose", "pad")

# An arm with a handful of transfers cannot anchor a verdict: at low counts the
# FIXED per-transfer overhead dominates ms/MB and manufactures apparent curvature.
# q_tp2_byp (28 transfers, 1.1 GB) reads 0.87 ms/MB against a population of ~0.087 --
# a 10x artefact from sample size alone. This is the min-of-two-runs trap in another
# costume (RL_DIRECTIONS section 6): never let an extreme endpoint carry a conclusion.
MIN_TRANSFERS = 200

MB = 1e6


def _metric(kv: dict, name: str, **labels) -> float | None:
    """Sum a Prometheus family, optionally filtered by label=value pairs."""
    total, seen = 0.0, False
    for key, val in kv.items():
        if key != name and not key.startswith(name + "{"):
            continue
        if any(f'{k}="{v}"' not in key for k, v in labels.items()):
            continue
        total += val
        seen = True
    return total if seen else None


def _buckets(kv: dict, name: str) -> dict[float, float]:
    out: dict[float, float] = {}
    for key, val in kv.items():
        if not key.startswith(name + "{"):
            continue
        m = re.search(r'le="([^"]+)"', key)
        if m:
            out[float(m.group(1))] = val
    return out


def read_arm(path: str) -> dict | None:
    """Extract the load-path counters from one arm, or None if unusable."""
    try:
        with open(path) as f:
            doc = json.load(f)
    except (OSError, json.JSONDecodeError):
        return None
    if not isinstance(doc, dict):
        return None                      # some arms are a bare list of records
    summary = doc.get("summary") or {}
    kv = summary.get("kv_offload") or {}
    if not kv:
        return None

    time_s = _metric(kv, "vllm:kv_offload_load_time_total")
    bytes_ = _metric(kv, "vllm:kv_offload_load_bytes_total")
    count = _metric(kv, "vllm:kv_offload_load_size_count")
    if not time_s or not bytes_ or not count:
        # Fall back to the transfer_type-split family (older arms).
        time_s = _metric(kv, "vllm:kv_offload_total_time_total", transfer_type="CPU_to_GPU")
        bytes_ = _metric(kv, "vllm:kv_offload_total_bytes_total", transfer_type="CPU_to_GPU")
        count = _metric(kv, "vllm:kv_offload_size_count", transfer_type="CPU_to_GPU")
    if not time_s or not bytes_ or not count:
        return None

    label = summary.get("label") or os.path.basename(path)
    keys = " ".join(kv).lower()
    model = "Llama" if "llama" in keys else ("Qwen" if "qwen" in keys else "unknown")
    name = os.path.basename(path).replace(".json", "")
    return {
        "arm": name,
        "label": label,
        "model": model,
        "path": path,
        "n_requests": summary.get("n_requests"),
        "transfers": count,
        "bytes": bytes_,
        "time_s": time_s,
        "mean_size_mb": bytes_ / count / MB,
        "mean_time_ms": time_s / count * 1e3,
        "ms_per_mb": time_s / (bytes_ / MB) * 1e3,
        "dosed": any(tag in name or tag in label for tag in DOSE_ARMS),
        "buckets": _buckets(kv, "vllm:kv_offload_load_size_bucket"),
    }


def fit(arms: list[dict]) -> dict | None:
    """Least squares of mean transfer time (ms) on mean transfer size (MB).

    Under time = a + b*bytes the intercept `a` is the fixed per-transfer overhead
    and `b` is the marginal cost per MB. A slow-then-fast knee cannot be fitted by
    one line: it shows up as a NEGATIVE intercept (the line must bend upward to
    reach the large-transfer points) together with a poor R^2. A large POSITIVE
    intercept with high R^2 is the ordinary fixed-overhead-plus-linear shape, which
    makes ms/MB fall with size -- the opposite of a knee.
    """
    pts = [(a["mean_size_mb"], a["mean_time_ms"]) for a in arms]
    n = len(pts)
    if n < 3:
        return None
    sx = sum(x for x, _ in pts); sy = sum(y for _, y in pts)
    mx, my = sx / n, sy / n
    sxx = sum((x - mx) ** 2 for x, _ in pts)
    sxy = sum((x - mx) * (y - my) for x, y in pts)
    if sxx == 0:
        return None
    b = sxy / sxx
    a = my - b * mx
    ss_tot = sum((y - my) ** 2 for _, y in pts)
    ss_res = sum((y - (a + b * x)) ** 2 for x, y in pts)
    return {
        "n": n,
        "intercept_ms": a,
        "slope_ms_per_mb": b,
        "r2": 1 - ss_res / ss_tot if ss_tot else float("nan"),
    }


def verdict(arms: list[dict]) -> dict:
    """Apply the pre-registered decision rule to one model's arms."""
    dropped = [a for a in arms if not a["dosed"] and a["transfers"] < MIN_TRANSFERS]
    usable = [a for a in arms
              if not a["dosed"] and a["transfers"] >= MIN_TRANSFERS]
    if len(usable) < 2:
        return {"verdict": "INCONCLUSIVE",
                "why": f"only {len(usable)} arm(s) with >= {MIN_TRANSFERS} transfers "
                       f"({len(dropped)} dropped as too small)",
                "dropped": len(dropped)}

    usable.sort(key=lambda a: a["mean_size_mb"])
    lo, hi = usable[0], usable[-1]
    size_range = hi["mean_size_mb"] / lo["mean_size_mb"] if lo["mean_size_mb"] else 0.0
    if size_range < 2.0:
        return {
            "verdict": "INCONCLUSIVE",
            "why": f"mean-size range only {size_range:.2f}x (need >= 2x)",
            "size_range": size_range,
        }

    ratio = hi["ms_per_mb"] / lo["ms_per_mb"] if lo["ms_per_mb"] else float("inf")
    if ratio >= 1.5:
        v = "KNEE SUPPORTED"
    elif 0.8 <= ratio <= 1.2:
        v = "LINEAR -- candidate ELIMINATED on the execution leg"
    else:
        v = "AMBIGUOUS -- between the falsifier band and the support threshold"
    out = {
        "verdict": v,
        "size_range": size_range,
        "ms_per_mb_ratio": ratio,
        "lo": lo["arm"], "lo_mb": lo["mean_size_mb"], "lo_ms_per_mb": lo["ms_per_mb"],
        "hi": hi["arm"], "hi_mb": hi["mean_size_mb"], "hi_ms_per_mb": hi["ms_per_mb"],
        "n_arms": len(usable), "dropped": len(dropped),
    }
    f = fit(usable)
    if f:
        out["fit"] = f
    return out


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[1])
    ap.add_argument("paths", nargs="+")
    ap.add_argument("--json", action="store_true", help="machine-readable output")
    args = ap.parse_args(argv)

    arms = [a for a in (read_arm(p) for p in sorted(args.paths)) if a]
    if not arms:
        print("no arms with usable load counters", file=sys.stderr)
        return 1

    by_model: dict[str, list[dict]] = {}
    for a in arms:
        by_model.setdefault(a["model"], []).append(a)
    verdicts = {m: verdict(v) for m, v in by_model.items()}

    if args.json:
        json.dump({"arms": arms, "verdicts": verdicts}, sys.stdout, indent=2, default=str)
        print()
        return 0

    for model, group in sorted(by_model.items()):
        group.sort(key=lambda a: a["mean_size_mb"])
        print(f"\n=== {model} — {len(group)} arm(s) ===")
        print(f"{'arm':<24}{'transfers':>10}{'mean MB':>10}{'mean ms':>10}"
              f"{'ms/MB':>10}{'GB total':>10}  note")
        for a in group:
            note = "DOSED — excluded" if a["dosed"] else ""
            print(f"{a['arm']:<24}{a['transfers']:>10,.0f}{a['mean_size_mb']:>10.2f}"
                  f"{a['mean_time_ms']:>10.2f}{a['ms_per_mb']:>10.4f}"
                  f"{a['bytes']/1e9:>10.1f}  {note}")
        v = verdicts[model]
        print(f"  -> {v['verdict']}")
        if v.get("dropped"):
            print(f"     ({v['dropped']} arm(s) dropped: under {MIN_TRANSFERS} transfers)")
        if "fit" in v:
            f = v["fit"]
            print(f"     fit over {f['n']} arms: time = {f['intercept_ms']:.2f} ms"
                  f" + {f['slope_ms_per_mb']:.4f} ms/MB x size,  R^2 = {f['r2']:.4f}")
        if "size_range" in v:
            print(f"     mean-size range {v['size_range']:.2f}x"
                  + (f"  ({v['lo']} -> {v['hi']})" if "lo" in v else ""))
        if "ms_per_mb_ratio" in v:
            print(f"     ms/MB ratio across that range: {v['ms_per_mb_ratio']:.3f}"
                  f"   (>=1.50 supports a knee; 0.80-1.20 falsifies it)")
        if "why" in v:
            print(f"     {v['why']}")

    # Cross-model comparison: the widest size lever we have.
    undosed = [a for a in arms
               if not a["dosed"] and a["transfers"] >= MIN_TRANSFERS]
    if len({a["model"] for a in undosed}) > 1:
        undosed.sort(key=lambda a: a["mean_size_mb"])
        lo, hi = undosed[0], undosed[-1]
        print(f"\n=== cross-model (widest lever, but CONFOUNDED: different model, TP, "
              f"geometry) ===")
        print(f"  {lo['arm']} ({lo['model']}): {lo['mean_size_mb']:.2f} MB/transfer, "
              f"{lo['ms_per_mb']:.4f} ms/MB")
        print(f"  {hi['arm']} ({hi['model']}): {hi['mean_size_mb']:.2f} MB/transfer, "
              f"{hi['ms_per_mb']:.4f} ms/MB")
        if lo["ms_per_mb"]:
            print(f"  size {hi['mean_size_mb']/lo['mean_size_mb']:.2f}x  ->  "
                  f"ms/MB {hi['ms_per_mb']/lo['ms_per_mb']:.3f}x")

    print("\nSCOPE: this is the load-EXECUTION leg. The counter times the transfer, not")
    print("the requesting sequence's wait for it. A null eliminates the non-linearity")
    print("candidate for execution only, and says nothing about queueing.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
