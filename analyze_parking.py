"""
analyze_parking.py -- step 1 of the Route-1 kill-test (#45): is parked time
removable, or conserved queueing?

Requests park in WAITING_FOR_REMOTE_KVS while their tier loads complete; the
DMA path is ~1.6% busy, so the parking is round-trip machinery, not bytes. A
clairvoyant prefetcher's ENTIRE prize is the removable fraction of that time.
The peer session's caution stands: at q_busy 0.92 much of the wait may be
queueing that merely relocates. So: measure, don't model.

METHOD. Every hiloc1200 arm on disk (13 of them, spanning LRU x6, two
oracles, three learned variants) reports TTFT, external hit rate, load ops
and the per-window kv_offload *lookup_async_delay* sums. Fit

    ttft_s  =  c0  +  c1 * miss_rate  +  c2 * parked_s_per_req

c1 absorbs recompute work; c2 is the MARGINAL COST OF A PARKED SECOND -- the
removable fraction. c2 ~ 0 means parking overlaps other requests' compute and
prefetch buys ~nothing at the mean; c2 ~ 1 means every parked second is paid
in TTFT and the prize is measured in seconds, not milliseconds.

CAVEATS, stated up front: arms span multiple days, so cross-day drift
(~40-100ms) sits in the residuals; m_single/m_loo/belady decorrelate hit rate
from parking (more hits => more loads => MORE parking), which is what makes
c1/c2 separable at all. This is a screening regression, not a paper number --
step 2 (big-GPU-cache A/B with anchors) is the clean measurement and only
runs if c2 here is meaningfully nonzero.
"""
from __future__ import annotations

import json
import os
import re

import numpy as np

ARMS = [
    # name, results json, serve log
    ("lru_lrn_warm", "results/hiloc_learned/warmup.json",
     "logs/serve_standard_lru_warmup.log"),
    ("lru_lrn_a1", "results/hiloc_learned/a1_lru.json",
     "logs/serve_standard_lru_a1_lru.log"),
    ("lru_lrn_a2", "results/hiloc_learned/a2_lru.json",
     "logs/serve_standard_lru_a2_lru.log"),
    ("m_single", "results/hiloc_learned/m_single.json",
     "logs/serve_learned_eviction_m_single.log"),
    ("m_loo", "results/hiloc_learned/m_loo.json",
     "logs/serve_learned_eviction_m_loo.log"),
    ("declog_mloo", "results/hiloc_learned/declog_mloo.json",
     "logs/serve_learned_eviction_declog_mloo.log"),
    ("declog_msing", "results/hiloc_learned/declog_msingle.json",
     "logs/serve_learned_eviction_declog_msingle.log"),
    ("lru_chk_c1", "results/hiloc_chunk/c1_lru.json",
     "logs/serve_standard_lru_c1_lru.log"),
    ("lru_chk_c2", "results/hiloc_chunk/c2_lru.json",
     "logs/serve_standard_lru_c2_lru.log"),
    ("lru_chk_warm", "results/hiloc_chunk/cwarm.json",
     "logs/serve_standard_lru_cwarm.log"),
    ("b_chunk", "results/hiloc_chunk/b_chunk.json",
     "logs/serve_chunk_belady_oracle_b_chunk.log"),
    ("belady", "results/hiloc_ceiling/b_oracle.json",
     "logs/serve_belady_oracle_b_oracle.log"),
    ("lru_ceil_a1", "results/hiloc_ceiling/a1_lru.json",
     "logs/archive/ceiling_standard_lru_a1_lru.log"),
    ("lru_ceil_a2", "results/hiloc_ceiling/a2_lru.json",
     "logs/archive/ceiling_standard_lru_a2_lru.log"),
]


def metric_total(text: str, name: str) -> float:
    return sum(float(m) for m in
               re.findall(rf"{name}_sum=([0-9.e+-]+)", text))


def load_arm(name, rj, lg):
    if not (os.path.exists(rj) and os.path.exists(lg)):
        return None
    s = json.load(open(rj))["summary"]
    text = open(lg, errors="ignore").read()
    hit = re.findall(r"External prefix cache hit rate: ([0-9.]+)%", text)
    if not hit:
        return None
    n = s["n_requests"]
    return {
        "name": name, "ttft": s["ttft_mean"],
        "hit": float(hit[-1]) / 100.0,
        "parked": metric_total(text, "kv_offload_tiering_lookup_async_delay_seconds") / n,
        "parked_outer": metric_total(text, "kv_offload_lookup_async_delay_seconds") / n,
        "load_ops": sum(float(m) for m in re.findall(
            r"kv_offload_load_size_count=([0-9.e+-]+)", text)),
    }


def main():
    rows = [r for r in (load_arm(*a) for a in ARMS) if r]
    print(f"{'arm':<14}{'ttft':>8}{'hit%':>7}{'parked/req':>11}"
          f"{'outer/req':>11}{'load_ops':>10}")
    for r in rows:
        print(f"{r['name']:<14}{r['ttft']:>8.3f}{r['hit']*100:>7.1f}"
              f"{r['parked']:>11.3f}{r['parked_outer']:>11.3f}"
              f"{r['load_ops']:>10.0f}")

    y = np.array([r["ttft"] for r in rows])
    X = np.column_stack([np.ones(len(rows)),
                         [1 - r["hit"] for r in rows],
                         [r["parked"] for r in rows]])
    coef, res, *_ = np.linalg.lstsq(X, y, rcond=None)
    pred = X @ coef
    r2 = 1 - ((y - pred) ** 2).sum() / ((y - y.mean()) ** 2).sum()
    print(f"\nfit over {len(rows)} arms:  "
          f"ttft = {coef[0]:.3f} + {coef[1]:.3f}*miss_rate "
          f"+ {coef[2]:.3f}*parked_s   R^2={r2:.3f}")
    print(f"residuals (ms): "
          f"{[f'{(y[i]-pred[i])*1000:+.0f}' for i in range(len(rows))]}")
    print(f"\nC2 = MARGINAL COST OF A PARKED SECOND = {coef[2]:+.3f}")
    print("  ~0   -> parking overlaps other compute; prefetch prize ~nil at the mean")
    print("  ~1   -> every parked second is paid in TTFT; prize is in SECONDS")
    print("  in between -> prize per request ~= c2 x parked_s_per_req")
    mean_parked = float(np.mean([r["parked"] for r in rows]))
    print(f"\nmean parked/req = {mean_parked:.3f}s  ->  implied prefetch prize "
          f"~= {coef[2]*mean_parked*1000:+.0f} ms/req  (screening estimate)")
    print("STEP-2 GATE: run the big-GPU-cache A/B only if the implied prize")
    print("is comfortably above the ~100ms live-detectability bar.")


if __name__ == "__main__":
    main()
