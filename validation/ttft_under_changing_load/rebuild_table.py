"""Rebuild slide 56's table (TTFT under changing load, three models) from the per-request result files, and compare every cell
with the slide (published_table.csv, read from the slide's own .pptx).

    python3 validation/ttft_under_changing_load/rebuild_table.py            # prints the table, then "105 of 105 cells match"

How each cell is computed (the method the slide used; no outlier removal, no filtering beyond the failed requests below):
  * one result file per policy per session: results/prefetch_ceiling/<session><model><arm>_s16b4.json, 2,000 requests each;
  * a session's value = the mean TTFT over that file's completed requests (the "whole run"), or over those of one condition
    (5 of the 84,000 requests behind the table failed mid-run with "Server disconnected" and have no TTFT; they are left out
    of the means, as on the slide, and listed when the script runs);
  * the condition of request i = the phase it falls in: the other jobs change every 200 requests, in the order
    quiet, SSD busy, CPU busy, both busy, quiet, CPU busy, SSD busy, quiet, both busy, quiet  (PHASES below);
  * the cell = the mean of the two sessions' values (one session runs the arms forward, the other in reverse), to 2 decimals.
Standard library only; exits 1 if any cell differs from the slide.
"""
import csv
import json
import os
import statistics
import sys

REPO = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
HERE = os.path.dirname(os.path.abspath(__file__))
RES = os.path.join(REPO, "results", "prefetch_ceiling")

PHASES = "q s c b q c s q b q".split()     # one letter per 200 requests: q quiet, s SSD busy, c CPU busy, b both busy
COLS = [("whole", None), ("quiet", "q"), ("ssd_busy", "s"), ("cpu_busy", "c"), ("both_busy", "b")]
ROWS = [("s", "Decision 1 + decision 2 (ours)"), ("x", "Decision 1 (ours)"), ("q", "Decision 1 (ours) + preload"),
        ("n", "Always recompute"), ("h", "Load + preload (CachedAttention)"), ("e", "Offline estimate (Mooncake-style)"),
        ("a", "Always load (LMCache)")]
MODELS = ["Llama-3.1-8B", "Qwen3-8B", "Mistral-7B"]


def sessions(model, arm):
    """The two result files behind a cell. Llama-3.1-8B's rows come from two runs joined through always recompute (run in
    both): s, x, q, n from the run with the no-probe fix (sessions dx1, dx2) and h, e, a from the run before it (dw1, dw2)."""
    if model == "Llama-3.1-8B":
        pre = ("lm_dx1v", "lm_dx2v") if arm in "sxqn" else ("lm_dw1v", "lm_dw2v")
    elif model == "Qwen3-8B":
        pre = ("lm_dn4w", "lm_dn5w")
    else:
        pre = ("lm_dn7m", "lm_dn8m")
    return [os.path.join(RES, f"{p}{arm}_s16b4.json") for p in pre]


FAILED = []


def session_values(path):
    rs = json.load(open(path))["results"]
    assert len(rs) == 2000, f"{path}: expected 2,000 requests"
    FAILED.extend((os.path.basename(path), r["index"], r["error"]) for r in rs if r.get("ttft") is None)
    rs = [r for r in rs if r.get("ttft") is not None]
    out = {"whole": statistics.mean(r["ttft"] for r in rs)}
    for col, ph in COLS[1:]:
        out[col] = statistics.mean(r["ttft"] for r in rs if PHASES[min(r["index"] // 200, 9)] == ph)
    return out


def main():
    FAILED.clear()
    slide = {}
    with open(os.path.join(HERE, "published_table.csv")) as f:
        for row in csv.DictReader(line for line in f if not line.startswith("#")):
            slide[(row["arm"], row["model"])] = row
    match = total = 0
    print(f"{'policy':36s}" + "".join(f"{m:>36s}" for m in MODELS))
    print(f"{'(mean TTFT, s)':36s}" + "   whole  quiet    ssd    cpu   both" * 3)
    for arm, name in ROWS:
        line = f"{name:36s}"
        for m in MODELS:
            vals = [session_values(p) for p in sessions(m, arm)]
            for col, _ in COLS:
                v = f"{statistics.mean(x[col] for x in vals):.2f}"
                ok = v == slide[(arm, m)][col]
                match += ok; total += 1
                line += f"{v:>6s}{' ' if ok else '!'}" if col != "whole" else f"   {v:>6s}{' ' if ok else '!'}"
        print(line)
    print(f"\nfailed requests left out (no TTFT): {len(FAILED)}")
    for f, i, e in sorted(set(FAILED)):
        print(f"  {f} request {i}: {str(e)[:60]}")
    print(f"\n{match} of {total} cells match the published table" + ("" if match == total else "  (cells marked ! differ)"))
    return 0 if match == total else 1


if __name__ == "__main__":
    sys.exit(main())
