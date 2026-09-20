#!/usr/bin/env python3
"""T104 -- THE SETUP-COST FIT (off-engine).  Is there a per-load fixed cost large enough that a LENGTH threshold exists?

THE QUESTION. Our fetch rule declines a hit iff t_load >= t_recompute. At RAG lengths both sides are linear in the hit
length L (load = L*bytes_per_token/B, recompute = L*c1), so L cancels and the rule is a per-(model, device) constant
(results/notes/mtds_eq9_binding_2026-09-10.md). The professors' token-size rule (LMCache paper sec 8.7) can only
re-enter through a per-load fixed SETUP cost:

    t_load = t_setup + (Q_ahead + bytes) / B          L* = t_setup / (c1 - bytes_per_token / B)

and L* is DEFINED ONLY when c1 > bytes_per_token / B (a load wins per token). Otherwise a load loses at every length
and there is no threshold at all -- the answer is the constant "decline".

WHAT IS READ (nothing is written to the repo unless --json is given; no engine, no GPU, no tier I/O):

  LMCache substrate   logs/serve_lmcache_<arm>.log. LMCache 0.5.4 prints one line per completed retrieve per rank:
                          [req_id=...] Retrieved N out of N required tokens (from M total tokens). size: X gb, cost Y ms
                      Y is REALISED (lmcache/v1/cache_engine.py:944, RetrieveStats end-start: storage fetch + broadcast
                      + to-GPU copy). X is GiB moved on that rank. On TP2 both ranks log the same request; one LOAD is
                      one request: bytes = sum over ranks, time = max over ranks (the request waits for the slower).
                      The line does NOT say which tier served the chunks (LMCache CPU buffer / OS page cache / the
                      drive; O_DIRECT is off) and carries no queue-ahead bytes. Both limits are stated in the output.

  Our own tier        logs/wait_decisions_<arm>.jsonl carries the rule's PREDICTION only:
                          wait_s = (inflight + tokens*bytes_per_token) / rate        (bounded_fs_tier.py:1176)
                      The realised per-load time IS measured (bounded_fs_tier.py:1856) but folded into an EMA and never
                      written per load. A regression of wait_s on bytes returns the model, not the device; this tool
                      verifies that identity and REFUSES to report such a fit as a measurement.
                      logs/serve_standard_lru_<arm>.log carries vLLM's own interval metrics for the DRAM->GPU leg
                      (kv_offload_load_time / _bytes / _size_count, CUDA-event timed). They are realised but aggregated
                      per logging interval and cover the GPU leg only, not the SSD leg; fitted and labelled as such.

REGISTERED CONDITIONS (data/task_queue.json, T104).
  PASSES IF a fit on >= 1,000 completed loads from banked LMCache arms (Llama and Qwen) reports t_setup with a CI, the
            chunk length below which a load cannot beat recompute at the measured rate, and the share of served hits
            below it.
  FAILS IF  the load timings are not recoverable per load from the banked logs.

Usage (repo root as the working directory):
    .venv/bin/python tools/t104_setup_fit.py                  # print the tables
    .venv/bin/python tools/t104_setup_fit.py --json           # also write results/sim/t104_setup_cost.json
    .venv/bin/python tools/t104_setup_fit.py --json --out /some/where/t104_setup_cost.json
"""
from __future__ import annotations

import argparse
import collections
import datetime
import glob
import json
import os
import re
import sys

import numpy as np

# ---------------------------------------------------------------------------------------------------------------------
# Constants. Every one names its source.
# ---------------------------------------------------------------------------------------------------------------------
CONSTANTS_SOURCE = "results/notes/mtds_eq9_binding_2026-09-10.md"
MODELS = {
    "llama": {"label": "Llama-2-7B TP2", "bytes_per_token": 524_288, "c1_s": 274e-6,
              "B_measured": 684e6, "B_nominal": 3.5e9},
    "qwen": {"label": "Qwen2.5-7B TP1", "bytes_per_token": 57_344, "c1_s": 213e-6,
             "B_measured": 1468e6, "B_nominal": 3.5e9},
}
CHUNK_TOKENS = 256          # LMCache chunk_size in every arm's config line (the smallest hit LMCache can serve)
MODAL_LOAD_TOKENS = 3328    # one cached document on this workload = 13 chunks (the modal load in every arm)
GIB = 1024 ** 3

# Which LMCache arms are BANKED, and where that is recorded. Arms outside these sets are fitted only in the
# sensitivity row ("every arm with a Retrieved line") and never in a headline.
BANKED_SETS = [
    ("T44", "tools/lmcache_ttft_table.py SETS", ["lm_l7_cpuonly", "lm_l7_disk", "lm_l7_disk_gated", "lm_l7_disk_adaptive"]),
    ("T46", "tools/lmcache_ttft_table.py SETS", ["lm_w9_cpuonly", "lm_w9_disk", "lm_w9_disk_wait"]),
    ("T49c11", "tools/lmcache_ttft_table.py SETS", ["lm_c11_cpuonly", "lm_c11_disk", "lm_c11_disk_wait"]),
    ("T54", "tools/lmcache_ttft_table.py SETS", ["lm_s1_rule", "lm_s1_rule_admit"]),
    ("T62", "tools/lmcache_ttft_table.py SETS", ["lm_a2_plain", "lm_a2_admit"]),
    ("T76", "tools/lmcache_ttft_table.py SETS", ["lm_s1_cpuonly", "lm_s1_disk", "lm_s1_disk_wait", "lm_s1_admit", "lm_s1_both"]),
    ("T53", "tools/lmcache_ttft_table.py SETS", ["lm_q1_cpuonly", "lm_q1_disk", "lm_q1_disk_wait", "lm_q1_admit", "lm_q1_both"]),
    ("T81", "results/notes/t81_stock_anchor_2026-09-11.md", ["lm_n1_cpuonly", "lm_n1_both"]),
    ("T82", "results/notes/t82_lmcache_mtds_2026-09-12.md",
     ["lm_m1_cpuonly", "lm_m1_disk", "lm_m1_disk_wait", "lm_m1_disk_mtdsn", "lm_m1_disk_mtdsm"]),
    ("T84", "results/notes/t84_stock_anchor_qwen_2026-09-12.md", ["lm_qn1_cpuonly", "lm_qn1_both"]),
    ("T87", "results/notes/t87_qwen_load_2026-09-12.md", ["lm_qLc32_cpuonly", "lm_qLc32_disk", "lm_qLc32_both"]),
    ("T88", "results/notes/t88_third_anchor_2026-09-13.md", ["lm_n2_cpuonly", "lm_n2_both"]),
]
BANKED_ARMS = {a: (exp, src) for exp, src, arms in BANKED_SETS for a in arms}

OUR_TIER_ARMS = {
    "llama": ["t89_x00_d1l", "t89_x05_d1l", "t89_x10_d1l", "t89_x20_d1l", "t90_rule_p1l", "t91_rule_p1l",
              "t80_rule_p1l", "t68_pol_p1l"],
    "qwen": ["flip_w7q", "t55_count_p1q", "t55_count_p2q", "t55_count_p3q", "t55_priced_p1q", "t55_priced_p2q",
             "t55_priced_p3q"],
}

QUANTILES = [0.05, 0.10, 0.25, 0.50, 0.75, 0.90]

_ANSI = re.compile(r"\x1b\[[0-9;]*m")
_RET = re.compile(
    r"^\((?P<proc>[A-Za-z0-9_]+) pid=\d+\) \[(?P<ts>\d{4}-\d\d-\d\d \d\d:\d\d:\d\d),(?P<ms>\d{3})\] LMCache INFO: "
    r"\[req_id=(?P<rid>[^\]]+)\] Retrieved (?P<ret>\d+) out of (?P<req>\d+) required tokens "
    r"\(from (?P<tot>\d+) total tokens\)\. size: (?P<gb>[0-9.]+) gb, cost (?P<cost>[0-9.]+) ms")
_REQID = re.compile(r"LMCache INFO: Reqid: (?P<rid>[^,]+), Total tokens (?P<total>\d+), Inference Engine computed tokens: "
                    r"(?P<computed>\d+), LMCache hit tokens: (?P<hit>\d+), need to load: (?P<need>-?\d+)")
_VLLM_KV = re.compile(r"vllm:(kv_offload_[a-z_]+)=([0-9.eE+-]+)")


# ---------------------------------------------------------------------------------------------------------------------
# The two pure functions the conclusions rest on (pinned by tests/test_t104_setup_fit.py)
# ---------------------------------------------------------------------------------------------------------------------
def ols(x, y):
    """Ordinary least squares y = a + b*x. Returns (a, b, r2, n). Raises ValueError if x has no spread."""
    x = np.asarray(x, dtype=float)
    y = np.asarray(y, dtype=float)
    n = int(x.size)
    if n < 2 or n != int(y.size):
        raise ValueError("ols needs two equal-length series of at least 2 points")
    sxx = float(np.sum((x - x.mean()) ** 2))
    if sxx <= 0.0:
        raise ValueError("ols: x has no spread -- intercept and slope are not separately identified")
    b = float(np.sum((x - x.mean()) * (y - y.mean())) / sxx)
    a = float(y.mean() - b * x.mean())
    ss_tot = float(np.sum((y - y.mean()) ** 2))
    ss_res = float(np.sum((y - (a + b * x)) ** 2))
    r2 = 1.0 - ss_res / ss_tot if ss_tot > 0 else 1.0
    return a, b, r2, n


def l_star(t_setup_s: float, c1_s: float, bytes_per_token: float, rate_bps: float):
    """Hit length (tokens) below which a load cannot beat recompute: solve t_setup + L*bpt/B = c1*L.

    Returns None when UNDEFINED: c1 <= bpt/B means a load loses per token, so it loses at every length and no length
    threshold exists (the constant answer is "decline"). A non-positive t_setup gives 0.0 (every length wins).
    """
    if rate_bps is None or rate_bps <= 0:
        return None
    margin = c1_s - bytes_per_token / float(rate_bps)
    if margin <= 0:
        return None
    return max(float(t_setup_s), 0.0) / margin


def share_below(tokens, threshold):
    """Share of hits whose length in tokens is strictly below the threshold. None threshold -> None."""
    if threshold is None:
        return None
    t = np.asarray(tokens, dtype=float)
    return float(np.mean(t < threshold)) if t.size else None


def breakeven_rate(c1_s: float, bytes_per_token: float) -> float:
    """The per-load delivered rate (bytes/s) above which L* is defined at all: c1 > bpt/B  <=>  B > bpt/c1."""
    return float(bytes_per_token) / float(c1_s)


def wilson(k: int, n: int, z: float = 1.959964):
    """95% Wilson interval for a share k/n."""
    if n <= 0:
        return None
    ph = k / n
    den = 1 + z * z / n
    mid = (ph + z * z / (2 * n)) / den
    half = z * ((ph * (1 - ph) / n + z * z / (4 * n * n)) ** 0.5) / den
    return [max(0.0, mid - half), min(1.0, mid + half)]


def win_share_by_length(loads: list, c1_s: float) -> list:
    """MODEL-FREE: the share of completed loads whose REALISED time beat recomputing the same tokens (t < c1*L), by hit
    length. A length threshold from a fixed cost predicts short hits lose MORE often than long ones; 'tokens cancel'
    predicts the share does not rise with length. No regression, no rate, no intercept enters this table."""
    buckets = [("< 3328 (short)", lambda t: t < MODAL_LOAD_TOKENS), ("3328 (one document)", lambda t: t == MODAL_LOAD_TOKENS),
               ("3329..6655", lambda t: MODAL_LOAD_TOKENS < t < 2 * MODAL_LOAD_TOKENS),
               ("6656 (two documents)", lambda t: t == 2 * MODAL_LOAD_TOKENS)]
    out = []
    for name, pred in buckets:
        sel = [l for l in loads if pred(l["tokens"])]
        if not sel:
            continue
        ratio = np.array([l["t_s"] / (c1_s * l["tokens"]) for l in sel])
        k = int(np.sum(ratio < 1.0))
        out.append({"hit_length_tokens": name, "n": len(sel), "n_beat_recompute": k, "share_beat_recompute": k / len(sel),
                    "ci_wilson": wilson(k, len(sel)), "median_load_over_recompute": float(np.median(ratio))})
    return out


def bootstrap_ols(x, y, groups=None, n_boot=2000, seed=104):
    """Percentile 95% CIs for (a, b) of y = a + b*x.

    groups=None  -> ROW bootstrap (resample loads).
    groups=array -> CLUSTER bootstrap (resample whole arms; a session is the unit that shares a congestion regime).
    Both are computed from sufficient statistics, so 2,000 resamples of 10^4 rows cost milliseconds.
    """
    x = np.asarray(x, dtype=float)
    y = np.asarray(y, dtype=float)
    rng = np.random.default_rng(seed)
    n = x.size
    a_s, b_s = [], []
    if groups is None:
        for _ in range(n_boot):
            idx = rng.integers(0, n, n)
            try:
                a, b, _, _ = ols(x[idx], y[idx])
            except ValueError:
                continue
            a_s.append(a); b_s.append(b)
    else:
        groups = np.asarray(groups)
        keys = sorted(set(groups.tolist()))
        stats = []
        for k in keys:
            m = groups == k
            xs, ys = x[m], y[m]
            stats.append((xs.size, xs.sum(), ys.sum(), (xs * xs).sum(), (xs * ys).sum()))
        stats = np.asarray(stats, dtype=float)
        for _ in range(n_boot):
            pick = rng.integers(0, len(keys), len(keys))
            nn, sx, sy, sxx, sxy = stats[pick].sum(axis=0)
            den = sxx - sx * sx / nn
            if den <= 0:
                continue
            b = (sxy - sx * sy / nn) / den
            a_s.append(sy / nn - b * sx / nn); b_s.append(b)
    if len(a_s) < 0.9 * n_boot:
        return None
    return {"a": [float(np.percentile(a_s, 2.5)), float(np.percentile(a_s, 97.5))],
            "b": [float(np.percentile(b_s, 2.5)), float(np.percentile(b_s, 97.5))], "n_boot": len(a_s)}


def two_level_line(x_lo, y_lo, x_hi, y_hi, q=None):
    """The line through one summary statistic (mean if q is None, else the q-quantile) at two load sizes."""
    f = (lambda v: float(np.mean(v))) if q is None else (lambda v: float(np.quantile(v, q)))
    s_lo, s_hi = f(y_lo), f(y_hi)
    b = (s_hi - s_lo) / (x_hi - x_lo)
    return s_lo - b * x_lo, b


# ---------------------------------------------------------------------------------------------------------------------
# Parsing
# ---------------------------------------------------------------------------------------------------------------------
def arm_class(arm: str) -> str:
    """By name. cpuonly = no disk configured; rule = a fetch rule that binds (declines drive hits); admit = store
    admission on (writes cut ~73%); disk = the tier as shipped (heavy write traffic, no fetch rule that binds)."""
    if arm.endswith("_cpuonly"):
        return "cpuonly"
    if arm.endswith(("_admit", "_both")):
        return "admit"
    if arm.endswith(("_disk_wait", "_rule", "_disk_mtdsm")):
        return "rule"
    return "disk"


def parse_lmcache_log(path: str) -> dict:
    """One serve log -> model, whether a disk is configured, the Retrieved rows and the per-request hit rows."""
    model, has_disk, rows, reqids = None, None, [], []
    with open(path, errors="replace") as fh:
        for line in fh:
            if "Retrieved" in line:
                m = _RET.match(_ANSI.sub("", line))
                if m:
                    ts = datetime.datetime.strptime(m["ts"], "%Y-%m-%d %H:%M:%S").timestamp() + int(m["ms"]) / 1e3
                    rows.append({"proc": m["proc"], "rid": m["rid"], "end": ts, "tokens": int(m["ret"]),
                                 "required": int(m["req"]), "bytes": float(m["gb"]) * GIB, "cost_s": float(m["cost"]) / 1e3})
            elif "Reqid:" in line:
                m = _REQID.search(_ANSI.sub("", line))
                if m:
                    reqids.append({"rid": m["rid"], "hit": int(m["hit"]), "need": int(m["need"])})
            elif model is None and "'model': '" in line:
                low = line.lower()
                model = "qwen" if "qwen" in low else ("llama" if "llama" in low else None)
            elif has_disk is None and "'local_disk': " in line:
                has_disk = "'local_disk': None" not in line
    return {"model": model, "has_disk": has_disk, "rows": rows, "reqids": reqids}


def group_loads(rows: list) -> tuple:
    """Per-rank Retrieved rows -> one LOAD per request: bytes = sum over ranks, t = max over ranks.

    Returns (loads, failed_costs_s, n_unpaired). A row with 0 retrieved tokens is a FAILED retrieve, not a completed
    load; its cost is kept aside (a call that moved nothing) and it is excluded from every fit. A request seen on fewer
    ranks than the arm has is unpaired and excluded.
    """
    procs = sorted({r["proc"] for r in rows})
    by = collections.defaultdict(lambda: collections.defaultdict(list))
    for r in rows:
        by[r["rid"]][r["proc"]].append(r)
    loads, failed, n_unpaired = [], [], 0
    for rid, per in by.items():
        k = min(len(per.get(p, [])) for p in procs)
        n_unpaired += sum(len(v) for v in per.values()) - k * len(procs)
        for i in range(k):
            parts = [per[p][i] for p in procs]
            if any(p["tokens"] == 0 for p in parts):
                failed.append(max(p["cost_s"] for p in parts))
                continue
            costs = [p["cost_s"] for p in parts]
            loads.append({"rid": rid, "tokens": parts[0]["tokens"], "bytes": sum(p["bytes"] for p in parts),
                          "t_s": max(costs), "n_ranks": len(parts), "end": max(p["end"] for p in parts),
                          "rank_rel_diff": ((max(costs) - min(costs)) / max(costs) if len(parts) > 1 and max(costs) > 0 else None)})
    return loads, failed, n_unpaired


def overlap_check(rows: list, slack_s: float = 0.002) -> tuple:
    """Do retrieves overlap in time WITHIN a rank? (n consecutive pairs, n where one starts before the previous ended.)
    start = log time - cost. If none overlap, no load ever queues behind another load inside LMCache, and whatever
    size-independent time the loads carry comes from outside it (the store stream, the page cache, the drive)."""
    per = collections.defaultdict(list)
    for r in rows:
        per[r["proc"]].append((r["end"] - r["cost_s"], r["end"]))
    n_pairs = n_overlap = 0
    for iv in per.values():
        iv.sort()
        for (s0, e0), (s1, _e1) in zip(iv, iv[1:]):
            n_pairs += 1
            n_overlap += s1 < e0 - slack_s
    return n_pairs, int(n_overlap)


def load_lmcache(repo: str) -> dict:
    arms = {}
    for path in sorted(glob.glob(os.path.join(repo, "logs", "serve_lmcache_*.log"))):
        arm = os.path.basename(path)[len("serve_lmcache_"):-len(".log")]
        p = parse_lmcache_log(path)
        if not p["rows"] or p["model"] not in MODELS:
            continue
        loads, failed, n_unpaired = group_loads(p["rows"])
        n_pairs, n_overlap = overlap_check(p["rows"])
        arms[arm] = {"model": p["model"], "has_disk": p["has_disk"], "class": arm_class(arm), "banked": arm in BANKED_ARMS,
                     "banked_by": list(BANKED_ARMS.get(arm, (None, None))), "loads": loads, "n_failed": len(failed), "failed_costs_s": failed,
                     "n_unpaired": n_unpaired, "n_rank_lines": len(p["rows"]), "overlap_pairs": n_pairs, "overlap_found": n_overlap, "reqids": p["reqids"],
                     "source": os.path.relpath(path, repo)}
    return arms


# ---------------------------------------------------------------------------------------------------------------------
# Fits on the LMCache substrate
# ---------------------------------------------------------------------------------------------------------------------
def fit_block(loads_by_arm: dict, n_boot: int, seed: int, min_n: int = 10) -> dict:
    """OLS t = a + b*bytes on the pooled loads of several arms, with a row CI and (>= 5 arms) an arm-cluster CI."""
    x = np.array([l["bytes"] for a in loads_by_arm for l in loads_by_arm[a]], dtype=float)
    y = np.array([l["t_s"] for a in loads_by_arm for l in loads_by_arm[a]], dtype=float)
    g = np.array([a for a in loads_by_arm for _ in loads_by_arm[a]])
    out = {"n": int(x.size), "n_arms": len([a for a in loads_by_arm if loads_by_arm[a]]),
           "n_distinct_sizes": int(len(set(np.round(x).tolist()))) if x.size else 0}
    if x.size < min_n or out["n_distinct_sizes"] < 2:
        out["fit"] = None
        out["why_no_fit"] = "fewer than %d loads" % min_n if x.size < min_n else "one load size only -- a and b not separable"
        return out
    a, b, r2, _ = ols(x, y)
    out["fit"] = {"t_setup_s": a, "s_per_byte": b, "implied_rate_Bps": (1.0 / b if b > 0 else None), "r2": r2}
    out["ci_row"] = bootstrap_ols(x, y, None, n_boot, seed)
    out["ci_arm_cluster"] = bootstrap_ols(x, y, g, n_boot, seed) if out["n_arms"] >= 5 else None
    out["min_t_s"] = float(y.min())
    out["min_t_tokens"] = None
    return out


def conservative_ci(block: dict):
    """The wider of the two CIs for t_setup (union of row and arm-cluster intervals)."""
    cis = [c["a"] for c in (block.get("ci_row"), block.get("ci_arm_cluster")) if c]
    if not cis:
        return None
    return [min(c[0] for c in cis), max(c[1] for c in cis)]


def quantile_profile(loads: list, bpt: int, n_boot: int, seed: int) -> list:
    """Intercept of the two-level line (3328 vs 6656 tokens) at several quantiles and at the mean.

    A FIXED setup cost is paid by every load, the fastest decile included, so it must show at every quantile. A
    size-independent WAIT (queueing behind unlogged write traffic) shows only in the upper quantiles and the mean.
    """
    lo = np.array([l["t_s"] for l in loads if l["tokens"] == MODAL_LOAD_TOKENS])
    hi = np.array([l["t_s"] for l in loads if l["tokens"] == 2 * MODAL_LOAD_TOKENS])
    if lo.size < 30 or hi.size < 30:
        return []
    x_lo, x_hi = MODAL_LOAD_TOKENS * bpt, 2 * MODAL_LOAD_TOKENS * bpt
    rng = np.random.default_rng(seed)
    out = []
    for q in QUANTILES + [None]:
        a, b = two_level_line(x_lo, lo, x_hi, hi, q)
        boots = []
        for _ in range(n_boot):
            ra, _ = two_level_line(x_lo, lo[rng.integers(0, lo.size, lo.size)], x_hi, hi[rng.integers(0, hi.size, hi.size)], q)
            boots.append(ra)
        out.append({"stat": "mean" if q is None else "q%02d" % round(q * 100), "t_setup_s": a,
                    "ci": [float(np.percentile(boots, 2.5)), float(np.percentile(boots, 97.5))],
                    "implied_rate_Bps": (1.0 / b if b > 0 else None), "n_lo": int(lo.size), "n_hi": int(hi.size)})
    return out


def l_star_table(model: str, t_setup_s: float, ci, fitted_rate) -> dict:
    """L* at the measured, nominal and fitted rates, for the point estimate and the CI's upper end."""
    m = MODELS[model]
    out = {}
    for name, rate in (("measured", m["B_measured"]), ("nominal", m["B_nominal"]), ("fitted", fitted_rate)):
        per_tok_load = (m["bytes_per_token"] / rate) if rate else None
        point = l_star(t_setup_s, m["c1_s"], m["bytes_per_token"], rate)
        upper = l_star(ci[1], m["c1_s"], m["bytes_per_token"], rate) if ci else None
        chunk_s = (CHUNK_TOKENS * per_tok_load) if per_tok_load else None
        out[name] = {"rate_Bps": rate, "load_us_per_token": (per_tok_load * 1e6 if per_tok_load else None),
                     "c1_us_per_token": m["c1_s"] * 1e6, "defined": point is not None,
                     "meaning_when_undefined": (None if point is not None else
                                                "c1 <= bytes_per_token/B: a load loses per token, so it loses at EVERY length; "
                                                "no length threshold exists and the constant answer is decline"),
                     "chunk_transfer_s": chunk_s, "t_setup_over_chunk_transfer": (t_setup_s / chunk_s if chunk_s else None),
                     "L_star_tokens": point, "L_star_tokens_at_ci_upper": upper,
                     "t_setup_needed_for_one_chunk_s": (CHUNK_TOKENS * (m["c1_s"] - per_tok_load)
                                                        if per_tok_load is not None and m["c1_s"] > per_tok_load else None)}
    return out


def analyse_lmcache(arms: dict, n_boot: int, seed: int) -> dict:
    res = {}
    for model, m in MODELS.items():
        mine = {a: v for a, v in arms.items() if v["model"] == model}
        banked = {a: v for a, v in mine.items() if v["banked"]}
        pick = lambda pool, pred: {a: [l for l in v["loads"] if pred(a, v, l)] for a, v in pool.items()}
        subsets = {
            "A_all_banked": pick(banked, lambda a, v, l: True),
            "B_cpuonly_banked": pick(banked, lambda a, v, l: v["has_disk"] is False),
            "C_short_rule_arms_banked": pick(banked, lambda a, v, l: v["class"] == "rule" and l["tokens"] < MODAL_LOAD_TOKENS),
            "D_class_disk_banked": pick(banked, lambda a, v, l: v["class"] == "disk"),
            "D_class_admit_banked": pick(banked, lambda a, v, l: v["class"] == "admit"),
            "D_class_rule_banked": pick(banked, lambda a, v, l: v["class"] == "rule"),
            "S_every_arm_with_a_retrieved_line": pick(mine, lambda a, v, l: True),
        }
        blocks = {}
        for name, lb in subsets.items():
            lb = {a: ls for a, ls in lb.items() if ls}
            blk = fit_block(lb, n_boot, seed)
            blk["arms"] = {a: len(ls) for a, ls in lb.items()}
            if blk.get("fit"):
                allc = [(l["t_s"], l["tokens"]) for ls in lb.values() for l in ls]
                tmin = min(allc)
                blk["min_t_s"], blk["min_t_tokens"] = tmin[0], tmin[1]
                ci = conservative_ci(blk)
                blk["t_setup_ci_conservative"] = ci
                blk["ci_excludes_zero_positive"] = bool(ci and ci[0] > 0)
                blk["L_star"] = l_star_table(model, blk["fit"]["t_setup_s"], ci, blk["fit"]["implied_rate_Bps"])
            blocks[name] = blk
        all_loads = [l for v in banked.values() for l in v["loads"]]
        tokens = [l["tokens"] for l in all_loads]
        hits = [r["hit"] for v in banked.values() for r in v["reqids"] if r["hit"] > 0]
        needs = [r["need"] for v in banked.values() for r in v["reqids"] if r["need"] > 0]
        dist = collections.Counter(tokens)
        for blk in blocks.values():
            if blk.get("L_star"):
                for row in blk["L_star"].values():
                    row["share_of_completed_loads_below"] = share_below(tokens, row["L_star_tokens"])
                    row["share_of_completed_loads_below_at_ci_upper"] = share_below(tokens, row["L_star_tokens_at_ci_upper"])
                    row["share_of_lookup_hits_below"] = share_below(hits, row["L_star_tokens"])
        per_arm_fit = {}
        for a, v in banked.items():
            n_lo = sum(1 for l in v["loads"] if l["tokens"] == MODAL_LOAD_TOKENS)
            n_hi = sum(1 for l in v["loads"] if l["tokens"] == 2 * MODAL_LOAD_TOKENS)
            if n_lo >= 30 and n_hi >= 30:
                blk = fit_block({a: v["loads"]}, max(200, n_boot // 4), seed)
                per_arm_fit[a] = {"t_setup_s": blk["fit"]["t_setup_s"], "ci_row": blk["ci_row"]["a"] if blk.get("ci_row") else None,
                                  "implied_rate_Bps": blk["fit"]["implied_rate_Bps"], "r2": blk["fit"]["r2"]}
        failed = [c for v in banked.values() for c in v["failed_costs_s"]]
        implied_bpt = (sum(l["bytes"] for l in all_loads) / sum(tokens)) if tokens else None
        res[model] = {
            "label": m["label"], "constants": dict(m, source=CONSTANTS_SOURCE),
            "n_completed_loads_banked": len(all_loads), "n_banked_arms_with_loads": len([1 for v in banked.values() if v["loads"]]),
            "n_failed_retrieves_excluded": sum(v["n_failed"] for v in banked.values()),
            "failed_retrieve_cost_median_s": (float(np.median(failed)) if failed else None),
            "chunk_recompute_s": CHUNK_TOKENS * m["c1_s"],
            "n_unpaired_rank_lines_excluded": sum(v["n_unpaired"] for v in banked.values()),
            "implied_bytes_per_token_from_logged_size": implied_bpt,
            "parsing_checks": {
                "rank_pairs": len([1 for l in all_loads if l["rank_rel_diff"] is not None]),
                "rank_time_disagreement_median": (float(np.median([l["rank_rel_diff"] for l in all_loads if l["rank_rel_diff"] is not None]))
                                                  if any(l["rank_rel_diff"] is not None for l in all_loads) else None),
                "consecutive_retrieve_pairs_within_a_rank": sum(v["overlap_pairs"] for v in banked.values()),
                "of_which_overlap_in_time": sum(v["overlap_found"] for v in banked.values())},
            "load_length_distribution_tokens": {str(k): dist[k] for k in sorted(dist)},
            "min_load_tokens": min(tokens) if tokens else None,
            "lookup_hit_tokens": {"n": len(hits), "min": min(hits) if hits else None,
                                  "share_below_one_chunk": share_below(hits, CHUNK_TOKENS)},
            "need_to_load_tokens": {"n": len(needs), "min": min(needs) if needs else None},
            "fits": blocks,
            "quantile_profile_all_banked": quantile_profile(all_loads, m["bytes_per_token"], max(200, n_boot // 4), seed),
            "breakeven_rate_Bps": breakeven_rate(m["c1_s"], m["bytes_per_token"]),
            "win_share_by_length_all_banked": win_share_by_length(all_loads, m["c1_s"]),
            "win_share_by_length_disk_class_banked": win_share_by_length(
                [l for v in banked.values() if v["class"] == "disk" for l in v["loads"]], m["c1_s"]),
            "quantile_profile_disk_class_banked": quantile_profile(
                [l for v in banked.values() if v["class"] == "disk" for l in v["loads"]], m["bytes_per_token"],
                max(200, n_boot // 4), seed),
            "per_arm": {a: {"n_loads": len(v["loads"]), "class": v["class"], "banked": v["banked"], "banked_by": v["banked_by"],
                            "has_disk": v["has_disk"], "n_failed": v["n_failed"], "source": v["source"],
                            "fit": per_arm_fit.get(a)}
                        for a, v in sorted(mine.items())},
        }
    return res


# ---------------------------------------------------------------------------------------------------------------------
# Our own tier: what the banked logs do and do not carry
# ---------------------------------------------------------------------------------------------------------------------
def check_decision_log(path: str) -> dict:
    """Is wait_s the model's own prediction? Find the bytes/token under which wait_s == (inflight + tokens*bpt)/rate."""
    rows = []
    with open(path) as fh:
        for line in fh:
            try:
                rows.append(json.loads(line))
            except ValueError:
                continue
    priced = [r for r in rows if r.get("rate", 0) > 0]
    best = None
    for model, m in MODELS.items():
        if not priced:
            break
        resid = [abs(r["wait_s"] - (r["inflight"] + r["tokens"] * m["bytes_per_token"]) / r["rate"]) for r in priced]
        cand = (float(np.max(resid)), model)
        best = cand if best is None or cand < best else best
    toks = [r["tokens"] for r in rows]
    fetched = [r for r in rows if not r.get("defer")]
    return {"n_rows": len(rows), "n_priced": len(priced), "n_fetched": len(fetched),
            "model_by_identity": best[1] if best else None, "identity_max_abs_residual_s": best[0] if best else None,
            "is_prediction_only": bool(best and best[0] < 1e-3),
            "ids_joinable_rlkv": bool(rows and "rlkv" in str(rows[-1].get("req_id", ""))),
            "tokens_min_p50_max": [int(np.min(toks)), int(np.median(toks)), int(np.max(toks))] if toks else None,
            "realised_fields": sorted(k for k in (rows[0] if rows else {}) if k in ("load_s", "realised_s", "dt", "elapsed_s"))}


def parse_vllm_load_intervals(path: str) -> list:
    """vLLM's DRAM->GPU interval metrics: (n transfers, bytes, CUDA-event seconds) per logging interval."""
    out = []
    with open(path, errors="replace") as fh:
        for line in fh:
            if "kv_offload_load_bytes" not in line:
                continue
            d = dict(_VLLM_KV.findall(line))
            try:
                out.append((float(d["kv_offload_load_size_count"]), float(d["kv_offload_load_bytes"]),
                            float(d["kv_offload_load_time"])))
            except (KeyError, ValueError):
                continue
    return out


def fit_gpu_leg(intervals_by_arm: dict, n_boot: int, seed: int) -> dict:
    """interval_time = a*n_transfers + b*bytes (no free intercept: an interval with no transfer logs no time)."""
    rows = np.array([r for v in intervals_by_arm.values() for r in v], dtype=float)
    if rows.shape[0] < 30:
        return {"n_intervals": int(rows.shape[0]), "fit": None}
    X, y = rows[:, :2], rows[:, 2]
    coef = np.linalg.lstsq(X, y, rcond=None)[0]
    rng = np.random.default_rng(seed)
    boots = []
    for _ in range(n_boot):
        idx = rng.integers(0, len(y), len(y))
        boots.append(np.linalg.lstsq(X[idx], y[idx], rcond=None)[0])
    boots = np.asarray(boots)
    return {"n_intervals": int(len(y)), "n_transfers": int(rows[:, 0].sum()), "arms": {a: len(v) for a, v in intervals_by_arm.items()},
            "fit": {"per_transfer_s": float(coef[0]), "s_per_byte": float(coef[1]),
                    "implied_rate_Bps": float(1.0 / coef[1]) if coef[1] > 0 else None},
            "ci_row": {"per_transfer_s": [float(np.percentile(boots[:, 0], 2.5)), float(np.percentile(boots[:, 0], 97.5))],
                       "s_per_byte": [float(np.percentile(boots[:, 1], 2.5)), float(np.percentile(boots[:, 1], 97.5))]},
            "what_it_is": "DRAM->GPU copy only, CUDA-event timed, aggregated per logging interval; NOT the SSD leg, NOT per load"}


def analyse_our_tier(repo: str, n_boot: int, seed: int) -> dict:
    res = {"decision_logs": {}, "gpu_leg": {}, "ssd_leg_async_lookup_delay": {}}
    for path in sorted(glob.glob(os.path.join(repo, "logs", "wait_decisions_*.jsonl"))):
        res["decision_logs"][os.path.relpath(path, repo)] = check_decision_log(path)
    for model, arm_list in OUR_TIER_ARMS.items():
        ivs, delay = {}, {}
        for arm in arm_list:
            p = os.path.join(repo, "logs", "serve_standard_lru_%s.log" % arm)
            if not os.path.exists(p):
                continue
            iv = parse_vllm_load_intervals(p)
            if iv:
                ivs[arm] = iv
            cnt = tot = 0.0
            with open(p, errors="replace") as fh:
                for line in fh:
                    if "kv_offload_tiering_lookup_async_delay_seconds_count" in line:
                        d = dict(_VLLM_KV.findall(line))
                        cnt += float(d.get("kv_offload_tiering_lookup_async_delay_seconds_count", 0))
                        tot += float(d.get("kv_offload_tiering_lookup_async_delay_seconds_sum", 0))
            if cnt:
                delay[arm] = {"n_lookups": int(cnt), "mean_delay_s": tot / cnt}
        res["gpu_leg"][model] = fit_gpu_leg(ivs, max(200, n_boot // 4), seed)
        res["ssd_leg_async_lookup_delay"][model] = {
            "per_arm": delay,
            "what_it_is": "vLLM histogram (count, sum) per logging interval of the wait for a secondary-tier promotion; "
                          "no bytes, no queue-ahead, not per load -- an aggregate mean only, so NO setup fit is possible"}
    return res


# ---------------------------------------------------------------------------------------------------------------------
# Verdict and printing
# ---------------------------------------------------------------------------------------------------------------------
def _largest_defined_l_star(block: dict):
    """Largest L* (at the CI's upper end) over the rates at which L* is defined; None if defined at no rate."""
    vals = [row["L_star_tokens_at_ci_upper"] for row in (block.get("L_star") or {}).values()
            if row.get("L_star_tokens_at_ci_upper") is not None]
    return max(vals) if vals else None


def verdict(lm: dict, ours: dict) -> dict:
    n_ok = all(lm[m]["n_completed_loads_banked"] >= 1000 for m in MODELS)
    fits_ok = all(lm[m]["fits"]["A_all_banked"].get("fit") for m in MODELS)
    per_model = {}
    for m in MODELS:
        A = lm[m]["fits"]["A_all_banked"]
        clean_name = "B_cpuonly_banked" if lm[m]["fits"]["B_cpuonly_banked"].get("fit") else "C_short_rule_arms_banked"
        clean = lm[m]["fits"][clean_name]
        meas = A["L_star"]["measured"] if A.get("L_star") else None
        clean_worst = _largest_defined_l_star(clean)
        cls = {k: lm[m]["fits"][k]["fit"]["t_setup_s"] for k in ("D_class_disk_banked", "D_class_admit_banked", "D_class_rule_banked")
               if lm[m]["fits"][k].get("fit")}
        qs = [q["t_setup_s"] for q in lm[m]["quantile_profile_all_banked"] if q["stat"] != "mean"]
        qd = {q["stat"]: q["t_setup_s"] for q in lm[m]["quantile_profile_disk_class_banked"]}
        per_model[m] = {
            "registered_fit": "A_all_banked", "n_registered": A["n"],
            "t_setup_registered_s": A["fit"]["t_setup_s"] if A.get("fit") else None,
            "t_setup_registered_ci": A.get("t_setup_ci_conservative"),
            "registered_ci_excludes_zero_positive": A.get("ci_excludes_zero_positive"),
            "registered_r2": A["fit"]["r2"] if A.get("fit") else None,
            "L_star_at_measured_rate_defined": bool(meas and meas["defined"]),
            "L_star_at_measured_rate_tokens": meas["L_star_tokens"] if meas else None,
            "share_of_completed_loads_below_at_measured_rate": meas["share_of_completed_loads_below"] if meas else None,
            "clean_path_fit": clean_name, "n_clean": clean["n"],
            "t_setup_clean_s": clean["fit"]["t_setup_s"] if clean.get("fit") else None,
            "t_setup_clean_ci": clean.get("t_setup_ci_conservative"),
            "clean_largest_L_star_tokens_any_defined_rate_ci_upper": clean_worst,
            "min_served_load_tokens": lm[m]["min_load_tokens"],
            "breakeven_rate_Bps": lm[m]["breakeven_rate_Bps"],
            "win_share_by_length_all_banked": {w["hit_length_tokens"]: w["share_beat_recompute"] for w in lm[m]["win_share_by_length_all_banked"]},
            "length_threshold_from_a_fixed_setup_cost_reaches_a_served_hit": (
                None if clean_worst is None else bool(clean_worst >= min(CHUNK_TOKENS, lm[m]["min_load_tokens"] or CHUNK_TOKENS))),
            "why_the_registered_intercept_is_not_a_setup_cost": {
                "intercept_by_arm_class_s": cls,
                "two_level_intercept_range_over_quantiles_s": [min(qs), max(qs)] if qs else None,
                "disk_class_two_level_intercept_by_quantile_s": qd,
                "r2": A["fit"]["r2"] if A.get("fit") else None},
        }
    ours_pred_only = all(v["is_prediction_only"] for v in ours["decision_logs"].values() if v["n_priced"])
    return {"registered_condition_met": "PASSES" if (n_ok and fits_ok) else "FAILS",
            "passes_if": "a fit on >= 1,000 completed loads from banked LMCache arms (Llama and Qwen) reporting t_setup with "
                         "a CI, the chunk length below which a load cannot beat recompute at the measured rate, and the "
                         "share of served hits below it",
            "fails_if": "the load timings are not recoverable per load from the banked logs",
            "lmcache_per_load_timings_recoverable": bool(n_ok),
            "lmcache_not_logged_per_load": ["which tier served each chunk (CPU buffer / page cache / drive)", "bytes queued ahead (reads AND writes)"],
            "our_tier_per_load_timings_recoverable": False,
            "our_tier_decision_logs_are_prediction_only": bool(ours_pred_only), "per_model": per_model}


def _ms(v):
    return "     n/a" if v is None else "%+8.2f" % (v * 1e3)


def _ci(ci):
    return "        n/a        " if not ci else "[%+8.2f, %+8.2f]" % (ci[0] * 1e3, ci[1] * 1e3)


def _tok(v):
    return "undefined" if v is None else "%9.1f" % v


def _pct(v):
    return "n/a" if v is None else "%.1f%%" % (100 * v)


def print_report(out: dict) -> None:
    P = print
    P("T104 -- the setup-cost fit. t_load = t_setup + bytes/B on REALISED per-load timings.")
    P("constants: %s" % CONSTANTS_SOURCE)
    for model, r in out["lmcache"].items():
        m = MODELS[model]
        P("")
        P("=" * 124)
        P("LMCache substrate -- %s   (bytes/token %d, c1 %.0f us/tok, B measured %.0f MB/s, nominal %.1f GB/s)"
          % (r["label"], m["bytes_per_token"], m["c1_s"] * 1e6, m["B_measured"] / 1e6, m["B_nominal"] / 1e9))
        P("completed loads in banked arms: %d over %d arms   (failed retrieves excluded: %d, median cost of one %s ms; "
          "unpaired rank lines: %d)" % (r["n_completed_loads_banked"], r["n_banked_arms_with_loads"], r["n_failed_retrieves_excluded"],
          "n/a" if r["failed_retrieve_cost_median_s"] is None else "%.1f" % (r["failed_retrieve_cost_median_s"] * 1e3),
          r["n_unpaired_rank_lines_excluded"]))
        pc = r["parsing_checks"]
        P("bytes/token implied by the logged sizes: %.0f   rank-pair time disagreement, median: %s over %d pairs   retrieves "
          "overlapping within a rank: %d of %d consecutive pairs" % (r["implied_bytes_per_token_from_logged_size"] or 0,
          "n/a" if pc["rank_time_disagreement_median"] is None else "%.2f%%" % (100 * pc["rank_time_disagreement_median"]),
          pc["rank_pairs"], pc["of_which_overlap_in_time"], pc["consecutive_retrieve_pairs_within_a_rank"]))
        P("load lengths (tokens: n): %s" % "  ".join("%s: %d" % kv for kv in r["load_length_distribution_tokens"].items()))
        P("")
        P("%-36s %6s %4s %9s %-21s %-21s %9s %6s" % ("fit (t in ms)", "n", "arms", "t_setup", "95% CI rows", "95% CI arm-cluster", "rate GB/s", "R2"))
        for name, b in r["fits"].items():
            if not b.get("fit"):
                P("%-36s %6d %4d   -- no fit: %s" % (name, b["n"], b["n_arms"], b.get("why_no_fit", "")))
                continue
            f = b["fit"]
            P("%-36s %6d %4d %s %s %s %9.2f %6.3f" % (name, b["n"], b["n_arms"], _ms(f["t_setup_s"]),
              _ci(b["ci_row"]["a"] if b.get("ci_row") else None), _ci(b["ci_arm_cluster"]["a"] if b.get("ci_arm_cluster") else None),
              (f["implied_rate_Bps"] or float("nan")) / 1e9, f["r2"]))
        P("")
        P("per banked arm (>= 30 loads at both 3328 and 6656 tokens) -- a fixed cost would be the same number in every row:")
        for a, v in r["per_arm"].items():
            if v.get("fit"):
                P("    %-22s %-7s n %5d  t_setup %s ms  CI %s  rate %6.2f GB/s  R2 %.3f" % (a, v["class"], v["n_loads"],
                  _ms(v["fit"]["t_setup_s"]), _ci(v["fit"]["ci_row"]), (v["fit"]["implied_rate_Bps"] or float("nan")) / 1e9, v["fit"]["r2"]))
        P("")
        P("two-level line (3328 vs 6656 tokens), intercept by quantile -- a FIXED cost is paid by the fastest loads too,")
        P("so it must show with the same sign and size at every quantile:")
        for title, key in (("all banked arms", "quantile_profile_all_banked"),
                           ("disk-class arms only (tier as shipped: most bytes come from the drive)", "quantile_profile_disk_class_banked")):
            P("  %s:" % title)
            for q in r[key]:
                P("    %-5s t_setup %s ms  CI %s   rate %6.2f GB/s   (n %d / %d)" % (q["stat"], _ms(q["t_setup_s"]), _ci(q["ci"]),
                  (q["implied_rate_Bps"] or float("nan")) / 1e9, q["n_lo"], q["n_hi"]))
        P("")
        P("MODEL-FREE: share of completed loads whose REALISED time beat recomputing the same tokens (t < c1*L), by hit length.")
        P("A length threshold from a fixed cost predicts SHORT hits lose more often; no fit, no rate, no intercept enters here:")
        for title, key in (("all banked arms", "win_share_by_length_all_banked"), ("disk-class arms only", "win_share_by_length_disk_class_banked")):
            P("  %s:" % title)
            for w in r[key]:
                P("    %-22s n %5d   beat recompute %5d = %5.1f%%  CI [%5.1f%%, %5.1f%%]   median load/recompute %.3f" % (
                  w["hit_length_tokens"], w["n"], w["n_beat_recompute"], 100 * w["share_beat_recompute"],
                  100 * w["ci_wilson"][0], 100 * w["ci_wilson"][1], w["median_load_over_recompute"]))
        P("")
        P("L* = t_setup / (c1 - bytes_per_token/B), tokens. 'undefined' = a load loses per token at EVERY length (no threshold).")
        P("L* is defined at all only above the break-even delivered rate bytes_per_token/c1 = %.2f GB/s." % (r["breakeven_rate_Bps"] / 1e9))
        P("one %d-token chunk recomputes in %.1f ms." % (CHUNK_TOKENS, r["chunk_recompute_s"] * 1e3))
        P("%-28s %-9s %11s %12s %13s %10s %12s %14s %13s" % ("fit", "rate", "load us/tok", "chunk xfer ms", "setup/chunk", "L* point",
                                                              "L* CI-upper", "loads < L*", "loads < L*up"))
        for name, b in r["fits"].items():
            if not b.get("L_star") or name.startswith("S_"):
                continue
            for rate, row in b["L_star"].items():
                P("%-28s %-9s %11s %12s %13s %10s %12s %14s %13s" % (name.replace("_banked", ""), rate,
                  "n/a" if row["load_us_per_token"] is None else "%.1f" % row["load_us_per_token"],
                  "n/a" if row["chunk_transfer_s"] is None else "%.2f" % (row["chunk_transfer_s"] * 1e3),
                  "n/a" if row["t_setup_over_chunk_transfer"] is None else "%.3f" % row["t_setup_over_chunk_transfer"],
                  _tok(row["L_star_tokens"]), _tok(row["L_star_tokens_at_ci_upper"]),
                  _pct(row.get("share_of_completed_loads_below")), _pct(row.get("share_of_completed_loads_below_at_ci_upper"))))
        P("smallest served load: %s tokens; smallest lookup hit: %s tokens; lookup hits below one %d-token chunk: %s of %d"
          % (r["min_load_tokens"], r["lookup_hit_tokens"]["min"], CHUNK_TOKENS,
             _pct(r["lookup_hit_tokens"]["share_below_one_chunk"]), r["lookup_hit_tokens"]["n"]))
    o = out["our_tier"]
    P("")
    P("=" * 124)
    P("OUR OWN TIER -- what the banked logs carry")
    P("decision logs: PREDICTION ONLY where the identity residual is ~0 (4-decimal rounding = 5e-05). NO setup fit is reported")
    P("from these -- a regression on the model's own prediction recovers the model, not the device:")
    for path, d in o["decision_logs"].items():
        P("    %-50s rows %6d fetched %6d  %-5s  max|wait_s - (inflight+tokens*bpt)/rate| = %s s  tokens %s  rlkv ids %s"
          % (path, d["n_rows"], d["n_fetched"], d["model_by_identity"],
             "n/a" if d["identity_max_abs_residual_s"] is None else "%.1e" % d["identity_max_abs_residual_s"],
             d["tokens_min_p50_max"], "yes" if d["ids_joinable_rlkv"] else "NO"))
    for model, g in o["gpu_leg"].items():
        if g.get("fit"):
            P("DRAM->GPU leg, %-5s: per-transfer fixed cost %+.2f ms  CI [%+.2f, %+.2f]  rate %.2f GB/s  (%d intervals, %d transfers, %d arms;"
              " interval aggregates, GPU leg only)" % (model, g["fit"]["per_transfer_s"] * 1e3, g["ci_row"]["per_transfer_s"][0] * 1e3,
              g["ci_row"]["per_transfer_s"][1] * 1e3, (g["fit"]["implied_rate_Bps"] or float("nan")) / 1e9, g["n_intervals"],
              g["n_transfers"], len(g["arms"])))
    P("SSD leg: vLLM logs only a (count, sum) histogram of the promotion wait per interval -- no bytes, no queue-ahead, not per")
    P("load. Aggregate mean wait per promoted lookup (NOT FITTED, shown so the reader sees what exists):")
    for model, d in o["ssd_leg_async_lookup_delay"].items():
        P("    %-5s %s" % (model, "  ".join("%s: %.2f s (n %d)" % (a, v["mean_delay_s"], v["n_lookups"]) for a, v in d["per_arm"].items())))
    v = out["verdict"]
    P("")
    P("=" * 124)
    P("REGISTERED CONDITION: %s" % v["registered_condition_met"])
    P("  passes if %s" % v["passes_if"])
    P("  fails if  %s" % v["fails_if"])
    P("  LMCache per-load timings recoverable: %s.  Not logged per load: %s." % (v["lmcache_per_load_timings_recoverable"],
      "; ".join(v["lmcache_not_logged_per_load"])))
    P("  Our tier per-load timings recoverable: %s (decision logs are prediction only: %s)."
      % (v["our_tier_per_load_timings_recoverable"], v["our_tier_decision_logs_are_prediction_only"]))
    for model, pm in v["per_model"].items():
        P("  %-5s REGISTERED FIT (all %d banked loads): t_setup %s ms CI %s  R2 %.3f" % (model, pm["n_registered"],
          _ms(pm["t_setup_registered_s"]), _ci(pm["t_setup_registered_ci"]), pm["registered_r2"]))
        P("        L* at the measured rate: %s; share of completed loads below it: %s" % (
          ("%.1f tokens" % pm["L_star_at_measured_rate_tokens"]) if pm["L_star_at_measured_rate_defined"]
          else "UNDEFINED (a load loses per token at every length)", _pct(pm["share_of_completed_loads_below_at_measured_rate"])))
        w = pm["why_the_registered_intercept_is_not_a_setup_cost"]
        P("        the pooled intercept does not behave as a fixed cost: by arm class %s ms; two-level intercept over quantiles %s ms"
          % ({k.replace("D_class_", "").replace("_banked", ""): round(x * 1e3) for k, x in w["intercept_by_arm_class_s"].items()},
             [round(x * 1e3) for x in w["two_level_intercept_range_over_quantiles_s"]] if w["two_level_intercept_range_over_quantiles_s"] else None))
        P("        CLEAN PATH (%s, n %d): t_setup %s ms CI %s -> largest L* at any defined rate, CI upper end: %s tokens"
          % (pm["clean_path_fit"], pm["n_clean"], _ms(pm["t_setup_clean_s"]), _ci(pm["t_setup_clean_ci"]),
             _tok(pm["clean_largest_L_star_tokens_any_defined_rate_ci_upper"]).strip()))
        P("        smallest served load %s tokens -> a length threshold from a fixed setup cost reaches a served hit: %s"
          % (pm["min_served_load_tokens"], pm["length_threshold_from_a_fixed_setup_cost_reaches_a_served_hit"]))


def find_repo(arg):
    if arg:
        return os.path.abspath(arg)
    cwd = os.getcwd()
    if os.path.isdir(os.path.join(cwd, "logs")):
        return cwd
    return os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def run(repo: str, n_boot: int = 2000, seed: int = 104) -> dict:
    arms = load_lmcache(repo)
    lm = analyse_lmcache(arms, n_boot, seed)
    ours = analyse_our_tier(repo, n_boot, seed)
    return {"task": "T104", "generated_by": "tools/t104_setup_fit.py", "n_boot": n_boot, "seed": seed,
            "model": "t_load = t_setup + bytes/B ; L* = t_setup/(c1 - bytes_per_token/B), defined only when c1 > bytes_per_token/B",
            "banked_sets": [{"experiment": e, "recorded_in": s, "arms": a} for e, s, a in BANKED_SETS],
            "lmcache": lm, "our_tier": ours, "verdict": verdict(lm, ours)}


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--repo", default=None, help="repo root (default: the working directory if it has logs/)")
    ap.add_argument("--json", action="store_true", help="write the banked json")
    ap.add_argument("--out", default=None, help="json path (default: <repo>/results/sim/t104_setup_cost.json)")
    ap.add_argument("--boot", type=int, default=2000)
    ap.add_argument("--seed", type=int, default=104)
    a = ap.parse_args(argv)
    repo = find_repo(a.repo)
    out = run(repo, a.boot, a.seed)
    print_report(out)
    if a.json or a.out:
        path = a.out or os.path.join(repo, "results", "sim", "t104_setup_cost.json")
        os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
        with open(path, "w") as fh:
            json.dump(out, fh, indent=1, sort_keys=False)
            fh.write("\n")
        print("\nwrote %s" % path)
    return 0


if __name__ == "__main__":
    sys.exit(main())
