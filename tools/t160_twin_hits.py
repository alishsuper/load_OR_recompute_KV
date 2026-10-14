#!/usr/bin/env python3
"""T160 -- do the GPU-hit twins still hit vLLM's prefix cache at a batch of 8? Read from vLLM's own counters.

    tools/t160_twin_hits.py METRICS.prom          (exit 0 PASS, 1 FAIL, 2 no counters)

The GPU-hit arms (T158's design) put each twin right after its original, so the twin's document prefix is in vLLM's GPU prefix
cache at reuse distance one. At B = 4 that held: vLLM counted 1.90-1.92 M prefix-cache hit tokens of 6.76-6.77 M queried, a
share of 0.280-0.283, against the 1.82 M the hit twins were designed to share (0.269 of the queried tokens, both models). A batch of
8 fills more of the GPU's 65,536-token cache with running requests, so a twin could find its prefix evicted -- and a "hit" twin
that missed would read as a cheap miss and pull the saving toward zero. The check: vLLM's hit share must be at least 90 % of the
designed share. If every twin missed the share would fall to about 0.01 (the few other shared tokens), so the floor separates
the two cleanly.
"""
import re
import sys

DESIGNED = 0.269          # 1,822,861 / 6,773,021 (Llama-2, hiloc4800LGh50) and 1,821,204 / 6,764,224 (Qwen2.5, hiloc4800QGh50)
FLOOR = round(0.9 * DESIGNED, 3)   # 0.242
SERIES = re.compile(r"^vllm:prefix_cache_(hits|queries)_total\{[^}]*\} ([0-9.eE+-]+)$", re.M)


def counters(text):
    """(hits, queries) summed over vLLM's series; None when the counters are absent."""
    got = {"hits": 0.0, "queries": 0.0}
    seen = False
    for kind, v in SERIES.findall(text):
        got[kind] += float(v); seen = True
    return (got["hits"], got["queries"]) if seen else None


def check(text):
    """('PASS' | 'FAIL' | 'NONE', share or None)."""
    c = counters(text)
    if c is None or c[1] <= 0:
        return "NONE", None
    share = c[0] / c[1]
    return ("PASS" if share >= FLOOR else "FAIL"), share


def main(argv=None):
    argv = sys.argv[1:] if argv is None else argv
    with open(argv[0], errors="replace") as fh:
        word, share = check(fh.read())
    if word == "NONE":
        print("TWIN HITS: no prefix-cache counters in the metrics")
        return 2
    print(f"TWIN HITS {word}: vLLM's prefix-cache hit share {share:.3f} (floor {FLOOR}, designed {DESIGNED}; B = 4 read 0.280-0.283)")
    return 0 if word == "PASS" else 1


if __name__ == "__main__":
    sys.exit(main())
