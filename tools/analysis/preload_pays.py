#!/usr/bin/env python3
"""When does a preload pay? (11-11, read-only; the user: "make a deep investigation of the existing logs for all the models we tried".)

A preload PAYS when reading the hit from the SSD into the CPU tier took less time than recomputing the hit would
(bytes / KV bytes a token x the prefill cost a token, both from the same arm's logs). Per plain-preload arm on record: the preloads that
moved bytes, the gigabytes, the read rate over the worker's promotion time, the share that paid, and the share a test priced at the
rate of the last three preloads (the throughput rule's "it pays" test, T239) would have started. Rank 0's lines; nothing is tuned.
"""
import argparse
import os
import re
import statistics

REPO = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
ARMS = (("Llama-2-7B", "no other job, up to 16", "lm_v7lp_s16b4"), ("Llama-2-7B", "no other job, up to 8", "lm_g0lp_s8b4"),
        ("Llama-3-8B", "no other job, up to 32", "lm_g4tp_s32b4"), ("Llama-3-8B", "no other job, up to 16", "lm_b8tp_s16b4"),
        ("Llama-3-8B", "earlier heavy writer", "lm_a4tp_s16b4"),
        ("Llama-3.1-8B", "paced writer (T240)", "lm_z8vq_s16b4"), ("Llama-3.1-8B", "heavy writer, fixed work (T241)", "lm_i5vq_s16b4"),
        ("Llama-3.1-8B", "earlier heavy writer", "lm_q7vp_s16b4"),
        ("Qwen3-8B", "earlier heavy writer", "lm_f5wp_s16b4"), ("Qwen3-14B", "earlier heavy writer", "lm_p6yp_s16b4"))
_PFW = re.compile(r"Worker_TP0.*RLKV-PF-W .*promoted=(\d+) pinned=\d+ bytes=(\d+) ms=(\d+)")
_PUS = re.compile(r"RLKV-DEC .* p_us=(\d+)")
CHUNK_TOKENS, LAST_N = 256, 3


def read(serve_text):
    """One arm: None without preloads that moved bytes or without a prefill cost; else its numbers."""
    pf = [(int(k), int(b), int(ms)) for k, b, ms in _PFW.findall(serve_text or "") if int(k) > 0 and int(b) > 0 and int(ms) > 0]
    pus = [int(x) for x in _PUS.findall(serve_text or "") if int(x) > 0]
    if len(pf) < 20 or not pus:
        return None
    p_us = statistics.median(pus); bpt = statistics.median(b / k / CHUNK_TOKENS for k, b, ms in pf)
    rec_s = lambda b: b / bpt * p_us / 1e6  # noqa: E731
    paid = [ms / 1e3 < rec_s(b) for k, b, ms in pf]
    start = []
    for i, (k, b, ms) in enumerate(pf):
        prev = pf[max(0, i - LAST_N):i]
        start.append(True if not prev else b / (sum(x[1] for x in prev) / sum(x[2] for x in prev)) / 1e3 < rec_s(b))
    gb = sum(b for k, b, ms in pf) / 1e9; sec = sum(ms for k, b, ms in pf) / 1e3
    return {"preloads": len(pf), "gb": gb, "mbps": gb / sec * 1e3, "paid": sum(paid) / len(pf), "would_start": sum(start) / len(pf),
            "kv_kb_token_rank": bpt / 1e3, "prefill_us_token": p_us}


def rows(root=REPO):
    out = []
    for model, setting, arm in ARMS:
        try:
            r = read(open(os.path.join(root, "logs", f"serve_lmcache_{arm}.log"), errors="ignore").read())
        except FileNotFoundError:
            r = None
        if r:
            out.append({"model": model, "setting": setting, "arm": arm, **r})
    return out


def main(argv=None):
    argparse.ArgumentParser(description=__doc__.split("\n")[0]).parse_args(argv)
    print(f"{'model':13} {'setting':32} preloads    GB   MB/s   paid  the test would start")
    for r in rows():
        print(f"{r['model']:13} {r['setting']:32} {r['preloads']:7d} {r['gb']:6.0f} {r['mbps']:6.0f}  {r['paid']:5.0%}  {r['would_start']:5.0%}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
