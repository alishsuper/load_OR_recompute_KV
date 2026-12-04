#!/usr/bin/env python3
"""SLO attainment and tail TTFT beside our means (11-05; the user: "yes, start the attainment analysis now"), the way Prof. Du's group
reports results (SlackServe: a per-request TTFT deadline M x R(P), R(P) the first-token time of a P-token prompt under low load;
attainment = the share of requests within their deadline; "Aggregated statistics can hide where these gains and costs occur").

    tools/analysis/attainment.py                       # the report
    tools/analysis/attainment.py --json <path>         # the slides' data (16_3, decision_2_P_1)

What is computed, from the banked arm files (every request's TTFT) and the workload (every request's prompt tokens):
  R(P) = P_REF[model] x P: the model's measured prefill cost per token on the quiet drive at the busy load (the registered constants of
  the offline-estimate baseline, the same for every run of a model) times the request's prompt tokens -- about 1.7-1.9 s here. No new
  run is needed; the reference is a little above an idle engine's price (T145: Llama-2 idle 233 against 288 us/token), so the deadlines
  are a little looser than SlackServe's low-load R(P).
  Per arm (requests pooled over the cell's sessions): mean, p50, p95, p99 TTFT; attainment at M in (2, 4, 6).
"""
import argparse
import json
import os
import sys

REPO = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
DECK = os.path.join(REPO, "slides", "11162026")
MS = (2, 4, 6)
P_REF = {"Llama-3-8B": 250, "Qwen2.5-7B": 270, "Llama-2-7B": 288,     # us/token: scripts/t219_shared_all.sh / t222's OFF_C constants
         "Llama-3.1-8B": 250,                                           # 11-07: T231 runs Llama-3.1 with Llama-3's constants (the same architecture); its workload is hiloc4800T3L
         "Qwen3-14B": 404,                                              # 11-08: Q14's pilot fit (lm_i6yz_s16b4, the quiet half); hiloc4800 tokenizes as Qwen2.5
         "Qwen3-8B": 286}                                               # 11-09: Q3's pilot fit (lm_p5wz_s16b4, RLKV_SCHED_OFFLINE_P_US=286); hiloc4800 tokenizes as Qwen2.5
TOKENIZER = {"hiloc4800T3L": "models/llama-3-8b-hf", "hiloc4800": "Qwen/Qwen2.5-7B-Instruct", "hiloc4800L": "models/llama-2-7b-hf",
             "hiloc4800Q16": "Qwen/Qwen2.5-7B-Instruct"}
NAME = {"n": "always-recompute", "a": "always-load", "e": "the estimate", "z": "decision 1", "p": "decision 1 + preload",
        "g": "decision 1 + decision 2", "c": "+ decision 2, room check", "d": "+ decision 2, drive gate", "f": "+ decision 2, E2", "w": "decision 1 + decision 2 (timing choice)"}
# slide -> groups: (title, model, workload, [(prefix, state)], model letter, arm kinds)
CELLS = {
    "16_2": [("Llama-3-8B, up to 8, the writer half the run", "Llama-3-8B", "hiloc4800T3L", [("lm_u8", "s8b4"), ("lm_v8", "s8b4")], "t", "naez"),
             ("Qwen2.5-7B, up to 8, the writer half the run", "Qwen2.5-7B", "hiloc4800", [("lm_u8", "s8b4"), ("lm_v8", "s8b4")], "q", "naez")],
    # 11-06: slide 17's arms (tools/wait_breakdown.CELLS_17: the quiet drive, Llama-3, two sessions a cell) by load -- the arms named per policy
    "17_2": [("Llama-3-8B, up to 8", "Llama-3-8B", "hiloc4800T3L", {"n": ["lm_c0tn_s8b4", "lm_d0tn_s8b4"], "a": ["lm_c0ta_s8b4", "lm_d0ta_s8b4"], "z": ["lm_c0tz_s8b4", "lm_d0tz_s8b4"],
                                                                   "p": ["lm_c0tp_s8b4", "lm_d0tp_s8b4"], "w": ["lm_n7tw_s8b4", "lm_p7tw_s8b4"]}, "t", "nazpw"),
             ("Llama-3-8B, up to 16", "Llama-3-8B", "hiloc4800T3L", {"n": ["lm_r8tn_s16b4"], "a": ["lm_r7ta_s16b4", "lm_u7ta_s16b4"], "z": ["lm_g4tz_s16b4", "lm_h4tz_s16b4"],
                                                                    "p": ["lm_g4tp_s16b4", "lm_h4tp_s16b4"], "w": ["lm_n7tw_s16b4", "lm_o7tw_s16b4"]}, "t", "nazpw"),   # T230 (11-06): n at 16 / 32, one session each
             ("Llama-3-8B, up to 32", "Llama-3-8B", "hiloc4800T3L", {"n": ["lm_t5tn_s32b4"], "a": ["lm_r7ta_s32b4", "lm_u7ta_s32b4"], "z": ["lm_q5tz_s32b4", "lm_r5tz_s32b4"],
                                                                    "p": ["lm_q5tp_s32b4", "lm_r5tp_s32b4"], "w": ["lm_q5tw_s32b4", "lm_r5tw_s32b4"]}, "t", "nazpw")],
    "decision_2_P": [("P2, run 1 (a4): Llama-3 at up to 16, 4 GB tier, the writer", "Llama-3-8B", "hiloc4800T3L", [("lm_a4", "s16b4")], "t", "naezpgcd"),   # 11-06: P2 replaces P / P'
                     ("P2, run 2 (b4): the same, reverse order", "Llama-3-8B", "hiloc4800T3L", [("lm_b4", "s16b4")], "t", "naezpgcd")],   # 11-09: H moved to its own view
    # 11-07: the same view for each per-model goal-1 slide (task S, part 3); a model joins when its task starts
    "decision_2_L31": [("L31, run 1 (g6): Llama-3.1 at up to 16, 4 GB tier, the writer", "Llama-3.1-8B", "hiloc4800T3L", [("lm_g6", "s16b4")], "v", "naezpgcd"),
                       ("L31, run 2 (h6): the same, reverse order", "Llama-3.1-8B", "hiloc4800T3L", [("lm_h6", "s16b4")], "v", "naezpgcd")],
    # 11-08 (the user): every goal-1 model slide has its SLO view; a group whose task has not run reads "not banked yet", a slide with none is not written
    "decision_2_Q14": [("Q14, run 1 (p6): Qwen3-14B at up to 16, 4 GB tier, the writer", "Qwen3-14B", "hiloc4800", [("lm_p6", "s16b4")], "y", "naezpgcdf"),
                       ("Q14*, run 2 (q6): the same, reverse order", "Qwen3-14B", "hiloc4800", [("lm_q6", "s16b4")], "y", "naezpgcdf")],
    # 11-09: Q3 (T229) joins once its pilot gave the reference cost (the old session held it until then)
    "decision_2_Q3": [("Q3, run 1 (f5): Qwen3-8B at up to 16, 4 GB tier, the writer", "Qwen3-8B", "hiloc4800", [("lm_f5", "s16b4")], "w", "naezpgcdf"),
                      ("Q3, run 2 (j5): the same, reverse order", "Qwen3-8B", "hiloc4800", [("lm_j5", "s16b4")], "w", "naezpgcdf")],
    # 11-09 (the user): the three result slides without an SLO view get one -- E2L, H (its block moved from decision_2_P), and G
    "decision_2_E2_L31": [("E2L, run 1 (q7): Llama-3.1 at up to 16, 4 GB tier, the writer", "Llama-3.1-8B", "hiloc4800T3L", [("lm_q7", "s16b4")], "v", "nzpgdf"),
                          ("E2L, run 2 (q8): the same, reverse order", "Llama-3.1-8B", "hiloc4800T3L", [("lm_q8", "s16b4")], "v", "nzpgdf")],
    "decision_2_H": [("H, run 1 (x3): Llama-3 at up to 32, 8 GB tier, the writer", "Llama-3-8B", "hiloc4800T3L", [("lm_x3", "s32b4")], "t", "naezpgcd")],
    "decision_1_G": [(f"G, {m}, up to {n} (runs {a}, {b} pooled)", m, w, [(f"lm_{a}", st), (f"lm_{b}", st)], letter, "ez")
                     for m, w, letter in (("Llama-3-8B", "hiloc4800T3L", "t"), ("Qwen2.5-7B", "hiloc4800", "q"), ("Llama-2-7B", "hiloc4800L", "l"))
                     for n, st, a, b in ((8, "s8b4", "e8", "f8"), (32, "s32b4", "g8", "h8"))],
    "decision_2_H31": [("H31, run 1 (m8): Llama-3.1 at up to 32, 8 GB tier, the writer", "Llama-3.1-8B", "hiloc4800T3L", [("lm_m8", "s32b4")], "v", "naezpgcdf"),
                       ("H31, run 2 (p8): the same, reverse order", "Llama-3.1-8B", "hiloc4800T3L", [("lm_p8", "s32b4")], "v", "naezpgcdf")],
}


def prompt_tokens(workload, n=1000, root=REPO, cache_dir=None):
    """Prompt tokens of the workload's first n requests, by index, with the model's own tokenizer; cached under the deck's data folder."""
    cache_dir = cache_dir or os.path.join(DECK, "data")
    cache = os.path.join(cache_dir, f"tokens_{workload}.json")
    if os.path.exists(cache):
        toks = json.load(open(cache))
        if len(toks) >= n:
            return toks[:n]
    from transformers import AutoTokenizer
    tok = AutoTokenizer.from_pretrained(TOKENIZER[workload], local_files_only=True)
    rows = []
    with open(os.path.join(root, "data", "workload", workload, "requests.jsonl")) as fh:
        for i, line in enumerate(fh):
            if i >= n:
                break
            rows.append(len(tok(json.loads(line)["prompt"]).input_ids))
    os.makedirs(cache_dir, exist_ok=True)
    json.dump(rows, open(cache, "w"))
    return rows


def requests_of(arm, root=REPO):
    """(index, ttft_s) of every answered request of a banked arm; None if the arm is not banked."""
    p = os.path.join(root, "results", "prefetch_ceiling", f"{arm}.json")
    if not os.path.exists(p):
        return None
    d = json.load(open(p))
    return [(x["index"], x["ttft"]) for x in d["results"] if x.get("ttft") is not None and not x.get("error")]


def q(v, p):
    v = sorted(v)
    return v[min(len(v) - 1, max(0, int(round(p * (len(v) - 1)))))]


def stats(reqs, toks, p_ref_us):
    """mean / p50 / p95 / p99 (s) and attainment at each M over the pooled requests."""
    tt = [t for _, t in reqs]
    att = {}
    for m in MS:
        att[m] = sum(1 for i, t in reqs if t <= m * p_ref_us * 1e-6 * toks[i]) / len(reqs)
    return dict(n=len(reqs), mean=sum(tt) / len(tt), p50=q(tt, .5), p95=q(tt, .95), p99=q(tt, .99), att={str(m): att[m] for m in MS})


def cells(root=REPO, cache_dir=None):
    out = {}
    for slide, groups in CELLS.items():
        out[slide] = []
        for title, model, workload, sessions, letter, kinds in groups:
            toks = prompt_tokens(workload, root=root, cache_dir=cache_dir)
            r_ref = P_REF[model] * 1e-6 * sum(toks) / len(toks)
            arms = {}
            for k in kinds:
                pooled, names, missing = [], [], []
                named = sessions[k] if isinstance(sessions, dict) else [f"{pfx}{letter}{k}_{state}" for pfx, state in sessions]   # 11-06: arms named per policy (17_2)
                for arm in named:
                    rq = requests_of(arm, root)
                    (names if rq is not None else missing).append(arm)
                    if rq is not None:
                        pooled += rq
                arms[k] = dict(name=NAME[k], arms=names, missing=missing, **(stats(pooled, toks, P_REF[model]) if pooled else {}))
            out[slide].append(dict(title=title, model=model, workload=workload, p_ref_us=P_REF[model], r_ref_s=r_ref, tokens_mean=sum(toks) / len(toks),
                                   sessions=(sorted(set(sum(sessions.values(), []))) if isinstance(sessions, dict) else [f"{p}{letter}?_{s}" for p, s in sessions]), arms=arms))
    return out


def report(out=print, root=REPO, cache_dir=None):
    d = cells(root, cache_dir)
    for slide, groups in d.items():
        out(f"\n######## slide {slide}")
        for g in groups:
            out(f"  {g['title']} -- R(P) = {g['p_ref_us']} us/token x {g['tokens_mean']:,.0f} tokens = {g['r_ref_s']:.2f} s; deadlines " +
                ", ".join(f"M={m}: {m * g['r_ref_s']:.1f} s" for m in MS))
            for k, a in g["arms"].items():
                if "mean" not in a:
                    out(f"    {a['name']:28s} not banked ({', '.join(a['missing'])})"); continue
                out(f"    {a['name']:28s} n {a['n']:5d}  mean {a['mean']:6.2f}  p50 {a['p50']:6.2f}  p95 {a['p95']:6.2f}  p99 {a['p99']:6.2f}  "
                    + "  ".join(f"M={m} {100 * a['att'][str(m)]:5.1f}%" for m in MS))
    return d


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--json", default=None)
    ap.add_argument("--root", default=REPO)
    a = ap.parse_args(argv)
    if a.json:
        json.dump(cells(a.root), open(a.json, "w"), indent=1); print("wrote", a.json); return 0
    report(root=a.root)
    return 0


if __name__ == "__main__":
    sys.exit(main())
