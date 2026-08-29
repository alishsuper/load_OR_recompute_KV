"""T20 dry run (08-29 16:50): replay the TTFT-reward bandit OFFLINE on a keep/bypass pair before the GPU pair.

For every request of a keep/bypass pair we know both outcomes (TTFT if fetched = keep arm, TTFT if
recomputed = bypass arm). Walk the requests in start order; the learner (bandit_gate.TTFTBandit)
decides from a pre-decision context, is rewarded with the outcome of the arm it chose, and updates.
This answers, before spending 4.5 h of GPU: how long until both arms are warm, how much of the
ceiling the learner takes once warm, and whether sigma / epsilon / min_updates are sane.

Context mapping (the online learner sees bytes/jobs/rate/store bytes; offline we have the request
sequence): [1, in_flight/8, min(since_last_seen,1000)/1000, prompt_chars/1e4, 0, ema_prev_ttft/5].
The cold-start fallback alternates fetch/recompute so both arms warm (online it is the adaptive rule,
which takes both actions over time). Same caveat as the offline learnability estimate: the
counterfactual comes from two arms whose queues diverge, and a policy acting online changes the
state it observes -- optimistic by an unknown margin; a same-session pair is the real test.

Usage: ttft_dry_run.py KEEP BYPASS [--workload data/workload/hiloc4800L/requests.jsonl]
                       [--results results/prefetch_ceiling] [--seeds 3] [--quick]
"""
from __future__ import annotations

import argparse
import itertools
import os
import statistics as st
import sys

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from bandit_gate import TTFTBandit  # noqa: E402
import gate_learnability as gl  # noqa: E402


def contexts(X, basis="linear"):
    infl = X[:, 3] / 8.0; since = np.minimum(X[:, 0], 1000) / 1000.0; chars = X[:, 1] / 1e4; ema = X[:, 5] / 5.0
    cols = [np.ones(len(X)), infl, since, chars, np.zeros(len(X)), ema, np.zeros(len(X))]   # dim 6 (bytes/rate wait) has no offline proxy
    if basis == "quad":   # squares and interactions: does a richer basis rescue the linear learner?
        cols += [infl ** 2, infl * ema, ema ** 2, since * infl, chars * infl]
    return np.column_stack(cols)


def simulate(C, ttk, ttb, sigma=1.0, epsilon=0.05, min_updates=20, seed=0):
    b = TTFTBandit(sigma=sigma, epsilon=epsilon, min_updates=min_updates, seed=seed, dim=C.shape[1])
    real, fetched, warm_at = [], [], None
    for n, (x, tk, tb) in enumerate(zip(C, ttk, ttb)):
        defer = b.decide(x, fallback_defer=(n % 2 == 1))
        r = tb if defer else tk
        b.update("defer" if defer else "fetch", x, r)
        real.append(r); fetched.append(not defer)
        if warm_at is None and b.warm:
            warm_at = n
    real = np.array(real); fetched = np.array(fetched)
    half = len(real) // 2
    return {"mean_s": float(real.mean()), "steady_s": float(real[half:].mean()), "fetch_rate": float(fetched.mean()),
            "steady_fetch_rate": float(fetched[half:].mean()), "warm_at": warm_at,
            "w_fetch": b.mean("fetch").round(3).tolist(), "w_defer": b.mean("defer").round(3).tolist()}


def run(keep_rows, byp_rows, workload=None, seeds=3, quick=False, grid=None, basis="linear"):
    X, y, idx = gl.build_dataset(keep_rows, byp_rows, workload)
    C = contexts(X, basis)
    ttk = np.array([keep_rows[i]["ttft"] for i in idx]); ttb = np.array([byp_rows[i]["ttft"] for i in idx])
    best_const = float(min(ttk.mean(), ttb.mean())); oracle = float(np.minimum(ttk, ttb).mean())
    half = len(ttk) // 2
    out = {"n": len(idx), "always_fetch_s": float(ttk.mean()), "always_recompute_s": float(ttb.mean()),
           "best_constant_s": best_const, "oracle_s": oracle, "ceiling_ms": 1000 * (best_const - oracle),
           "steady_best_constant_s": float(min(ttk[half:].mean(), ttb[half:].mean())),
           "steady_oracle_s": float(np.minimum(ttk, ttb)[half:].mean()), "configs": []}
    if grid is None:
        grid = [(1.0, 0.05, 20)] if quick else list(itertools.product((0.3, 1.0, 3.0), (0.02, 0.05, 0.1), (20, 50)))
    for sigma, eps, mu in grid:
        rs = [simulate(C, ttk, ttb, sigma, eps, mu, seed) for seed in range(seeds)]
        out["configs"].append({"sigma": sigma, "epsilon": eps, "min_updates": mu,
                               "mean_s": st.mean(r["mean_s"] for r in rs), "steady_s": st.mean(r["steady_s"] for r in rs),
                               "fetch_rate": st.mean(r["fetch_rate"] for r in rs),
                               "steady_fetch_rate": st.mean(r["steady_fetch_rate"] for r in rs),
                               "warm_at": st.mean(r["warm_at"] for r in rs if r["warm_at"] is not None) if any(r["warm_at"] is not None for r in rs) else None,
                               "w_fetch": rs[0]["w_fetch"], "w_defer": rs[0]["w_defer"]})
    out["configs"].sort(key=lambda c: c["steady_s"])
    return out


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("keep"); ap.add_argument("bypass")
    ap.add_argument("--workload", default="data/workload/hiloc4800L/requests.jsonl")
    ap.add_argument("--results", default="results/prefetch_ceiling")
    ap.add_argument("--seeds", type=int, default=3); ap.add_argument("--quick", action="store_true")
    ap.add_argument("--basis", choices=("linear", "quad"), default="linear")
    a = ap.parse_args(argv)
    keep = gl.load_rows(os.path.join(a.results, a.keep + ".json")); byp = gl.load_rows(os.path.join(a.results, a.bypass + ".json"))
    r = run(keep, byp, gl.load_workload(a.workload), a.seeds, a.quick, basis=a.basis)
    c0 = r["steady_best_constant_s"]; o0 = r["steady_oracle_s"]
    print(f"TTFT DRY RUN [{a.basis}] {a.keep}:{a.bypass}  n={r['n']}  always-fetch {r['always_fetch_s']:.3f}  always-recompute {r['always_recompute_s']:.3f}  "
          f"oracle {r['oracle_s']:.3f}  ceiling {r['ceiling_ms']:.0f} ms  (steady half: constant {c0:.3f}, oracle {o0:.3f})")
    print(f"  {'sigma':>5} {'eps':>5} {'minU':>5} | {'mean':>6} {'steady':>7} {'vs const':>9} {'share':>6} | {'fetch%':>6} {'warm@':>6} | w_fetch / w_defer")
    for c in r["configs"]:
        gain = 1000 * (c0 - c["steady_s"]); share = gain / (1000 * (c0 - o0)) if c0 > o0 else float("nan")
        print(f"  {c['sigma']:>5} {c['epsilon']:>5} {c['min_updates']:>5} | {c['mean_s']:6.3f} {c['steady_s']:7.3f} {gain:+8.0f}ms {100*share:5.0f}% | {100*c['steady_fetch_rate']:5.0f}% {str(c['warm_at']):>6} | {c['w_fetch']} / {c['w_defer']}")
    best = r["configs"][0]
    print(f"  best steady config: sigma {best['sigma']} eps {best['epsilon']} min_updates {best['min_updates']} -> {1000*(c0-best['steady_s']):+.0f} ms vs the best constant on the steady half (offline, optimistic)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
